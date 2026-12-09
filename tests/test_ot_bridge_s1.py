"""Unit tests for Sprint S1 OpenPLC v4 adapter, PyModbus bridge, and closed-loop co-simulation (using controlled test doubles)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from services.ot_bridge.cosim import run_closed_loop_cosim
from services.ot_bridge.modbus_client import (
    FeederMeasurements,
    ModbusBridgeError,
    OpenPLCModbusClient,
    SupervisoryOutputs,
    from_uint16,
    to_uint16,
)
from services.ot_bridge.openplc_client import OpenPLCBridgeError, OpenPLCRuntimeClient


def test_openplc_client_requires_login_before_control() -> None:
    client = OpenPLCRuntimeClient("https://127.0.0.1:8444", verify_ssl=False)
    with pytest.raises(OpenPLCBridgeError):
        client.ping()


def test_openplc_client_rejects_insecure_tls_for_non_localhost() -> None:
    with pytest.raises(OpenPLCBridgeError, match="localhost"):
        OpenPLCRuntimeClient("https://plc.example.com:8443", verify_ssl=False)


def test_openplc_client_upload_and_compile_success() -> None:
    client = OpenPLCRuntimeClient("https://127.0.0.1:8444", verify_ssl=False)
    client._token = "test-jwt"

    mock_http = MagicMock()
    mock_http.__enter__.return_value = mock_http
    mock_http.post.return_value = MagicMock(
        status_code=200,
        json=lambda: {"UploadFileFail": "", "CompilationStatus": "COMPILING"},
    )
    mock_http.get.side_effect = [
        MagicMock(status_code=200, json=lambda: {"status": "COMPILING", "exit_code": None, "logs": []}),
        MagicMock(status_code=200, json=lambda: {"status": "SUCCESS", "exit_code": 0, "logs": ["OK"]}),
    ]

    with patch.object(client, "_client", return_value=mock_http):
        res = client.upload_and_compile(b"PK\x03\x04", poll_timeout_seconds=5.0, poll_interval_seconds=0.01)
        assert res.status == "SUCCESS"
        assert res.exit_code == 0


def test_signed_int16_encoding_and_measurement_bounds() -> None:
    assert to_uint16(-78) == 65458
    assert from_uint16(65458) == -78
    assert to_uint16(32767) == 32767
    assert from_uint16(32767) == 32767
    assert to_uint16(-32768) == 32768
    assert from_uint16(32768) == -32768

    with pytest.raises(ModbusBridgeError):
        to_uint16(40000)

    with pytest.raises(ModbusBridgeError):
        FeederMeasurements(-10, 500, 0).validate()


def test_modbus_client_write_and_read_roundtrip_double() -> None:
    mb = OpenPLCModbusClient(host="127.0.0.1", port=503, mw_register_base=3)
    fake_tcp = MagicMock()
    fake_tcp.connect.return_value = True
    fake_tcp.write_registers.return_value = MagicMock(isError=lambda: False)
    fake_tcp.read_coils.return_value = MagicMock(isError=lambda: False, bits=[True, False, False])
    fake_tcp.read_holding_registers.return_value = MagicMock(isError=lambda: False, registers=[1, 42, 1])
    mb._client = fake_tcp

    mb.connect()
    mb.write_measurements(FeederMeasurements(940, 850, -78, input_seq=1))
    out = mb.read_outputs()
    mb.close()

    assert out.load_shed_stage1 is True
    assert out.load_shed_stage2 is False
    assert out.pv_curtail is False
    assert out.supervisory_action_code == 1
    assert out.heartbeat_counter == 42
    assert out.ack_seq == 1


def test_closed_loop_cosim_idempotent_repeated_actuator_and_status() -> None:
    fake_mb = MagicMock(spec=OpenPLCModbusClient)
    # Initial read + 2 consecutive steps where LoadShedStage1Cmd stays True
    fake_mb.read_outputs.side_effect = [
        SupervisoryOutputs(False, False, False, 0, 10, 0),
        SupervisoryOutputs(True, False, False, 1, 11, 1),
        SupervisoryOutputs(True, False, False, 1, 12, 2),
    ]

    res = run_closed_loop_cosim(
        modbus_client=fake_mb,
        scenario="peak_profile",
        steps=2,
        load_scale_pct=120.0,
        sgen_scale_pct=50.0,
        sync_timeout_seconds=1.0,
        poll_interval_seconds=0.0,
    )
    assert res["cosim_status"] == "COMPLETED"
    assert res["operational_safety_certified"] is False
    assert len(res["trace"]) == 2
    step1 = res["trace"][0]
    step2 = res["trace"][1]
    assert step1["applied_factors"]["load_factor"] == 0.75
    assert step2["applied_factors"]["load_factor"] == 0.75
    # Repeated Stage 1 shed must NOT shrink load cumulatively (0.75^2)
    assert step2["after"]["total_load_p_mw"] == step1["after"]["total_load_p_mw"]
    assert len(res["deterministic_numerical_hash"]) == 64


def test_closed_loop_cosim_times_out_when_ack_stale() -> None:
    fake_mb = MagicMock(spec=OpenPLCModbusClient)
    # Heartbeat never advances and ack_seq stays 0
    fake_mb.read_outputs.return_value = SupervisoryOutputs(False, False, False, 0, 10, 0)

    res = run_closed_loop_cosim(
        modbus_client=fake_mb,
        scenario="baseline",
        steps=1,
        sync_timeout_seconds=0.1,
        poll_interval_seconds=0.01,
    )
    assert res["cosim_status"] == "INCONCLUSIVE"
    assert "timed out" in res["error"]


def test_closed_loop_cosim_returns_inconclusive_on_modbus_failure() -> None:
    fake_mb = MagicMock(spec=OpenPLCModbusClient)
    fake_mb.connect.side_effect = ModbusBridgeError("Connection refused")

    res = run_closed_loop_cosim(modbus_client=fake_mb, scenario="baseline", steps=2)
    assert res["cosim_status"] == "INCONCLUSIVE"
    assert "Connection refused" in res["error"]

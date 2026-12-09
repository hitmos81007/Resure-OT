"""PyModbus TCP adapter for OpenPLC Runtime v4 supervisory load-management I/O."""

from __future__ import annotations

from dataclasses import dataclass

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException


class ModbusBridgeError(RuntimeError):
    """Raised when Modbus TCP communication fails, values are out of bounds, or an exception response occurs."""


INT16_MIN = -32768
INT16_MAX = 32767


def _validate_int16(name: str, val: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ModbusBridgeError(f"Measurement '{name}' must be an integer, got {type(val).__name__}.")
    if not (INT16_MIN <= val <= INT16_MAX):
        raise ModbusBridgeError(f"Measurement '{name}'={val} exceeds int16 bounds [{INT16_MIN}, {INT16_MAX}].")
    return val


def to_uint16(val: int) -> int:
    """Encode signed 16-bit integer as two's complement uint16 for Modbus holding register."""
    _validate_int16("value", val)
    return val & 0xFFFF


def from_uint16(val: int) -> int:
    """Decode Modbus uint16 register to signed 16-bit integer."""
    if not (0 <= val <= 0xFFFF):
        raise ModbusBridgeError(f"Register value {val} out of uint16 range [0, 65535].")
    return val - 0x10000 if val >= 0x8000 else val


@dataclass(frozen=True)
class FeederMeasurements:
    """Measurements written to OpenPLC %MW0..%MW3 (Holding Registers at mw_register_base)."""

    feeder_min_voltage_milli_pu: int  # %MW0: e.g. 940 = 0.940 pu
    max_line_loading_pct_x10: int     # %MW1: e.g. 850 = 85.0%
    external_grid_power_kw: int       # %MW2: signed kW (two's complement int16)
    input_seq: int = 1                # %MW3: sequence number echoed to %QW2 AckSeq

    def validate(self) -> None:
        _validate_int16("feeder_min_voltage_milli_pu", self.feeder_min_voltage_milli_pu)
        _validate_int16("max_line_loading_pct_x10", self.max_line_loading_pct_x10)
        _validate_int16("external_grid_power_kw", self.external_grid_power_kw)
        _validate_int16("input_seq", self.input_seq)
        if self.feeder_min_voltage_milli_pu < 0 or self.max_line_loading_pct_x10 < 0:
            raise ModbusBridgeError("Voltage (mPU) and line loading (%x10) cannot be negative.")


@dataclass(frozen=True)
class SupervisoryOutputs:
    """Outputs read from OpenPLC %QX0.0..%QX0.2 (coils 0..2) and %QW0..%QW2 (holding registers 0..2)."""

    load_shed_stage1: bool
    load_shed_stage2: bool
    pv_curtail: bool
    supervisory_action_code: int
    heartbeat_counter: int
    ack_seq: int


class OpenPLCModbusClient:
    """Bounded Modbus TCP client for OpenPLC Runtime v4."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 502,
        unit_id: int = 1,
        timeout_seconds: float = 3.0,
        mw_register_base: int = 1024,
        coil_base: int = 0,
        qw_register_base: int = 0,
    ) -> None:
        self.host = host
        self.port = port
        self.unit_id = unit_id
        self.timeout_seconds = timeout_seconds
        self.mw_register_base = mw_register_base
        self.coil_base = coil_base
        self.qw_register_base = qw_register_base
        self._client = ModbusTcpClient(host=self.host, port=self.port, timeout=self.timeout_seconds)

    def connect(self) -> None:
        if not self._client.connect():
            raise ModbusBridgeError(f"Failed to connect to Modbus TCP endpoint {self.host}:{self.port}.")

    def close(self) -> None:
        self._client.close()

    def write_measurements(self, m: FeederMeasurements) -> None:
        m.validate()
        values = [
            to_uint16(m.feeder_min_voltage_milli_pu),
            to_uint16(m.max_line_loading_pct_x10),
            to_uint16(m.external_grid_power_kw),
            to_uint16(m.input_seq),
        ]
        try:
            rr = self._client.write_registers(
                address=self.mw_register_base,
                values=values,
                device_id=self.unit_id,
            )
        except ModbusException as exc:
            raise ModbusBridgeError(f"Modbus write_registers error: {exc}") from exc
        if rr.isError():
            raise ModbusBridgeError(f"Modbus write_registers returned error response: {rr}")

    def read_outputs(self) -> SupervisoryOutputs:
        try:
            coils = self._client.read_coils(
                address=self.coil_base,
                count=3,
                device_id=self.unit_id,
            )
            regs = self._client.read_holding_registers(
                address=self.qw_register_base,
                count=3,
                device_id=self.unit_id,
            )
        except ModbusException as exc:
            raise ModbusBridgeError(f"Modbus read error: {exc}") from exc

        if coils.isError():
            raise ModbusBridgeError(f"Modbus read_coils returned error response: {coils}")
        if regs.isError():
            raise ModbusBridgeError(f"Modbus read_holding_registers returned error response: {regs}")

        return SupervisoryOutputs(
            load_shed_stage1=bool(coils.bits[0]),
            load_shed_stage2=bool(coils.bits[1]),
            pv_curtail=bool(coils.bits[2]),
            supervisory_action_code=from_uint16(int(regs.registers[0])),
            heartbeat_counter=from_uint16(int(regs.registers[1])),
            ack_seq=from_uint16(int(regs.registers[2])),
        )

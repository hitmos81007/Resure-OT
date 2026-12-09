"""PyModbus TCP adapter for OpenPLC Runtime v4 supervisory load-management I/O."""

from __future__ import annotations

from dataclasses import dataclass

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException


class ModbusBridgeError(RuntimeError):
    """Raised when Modbus TCP communication fails or returns an exception response."""


@dataclass(frozen=True)
class FeederMeasurements:
    """Measurements written to OpenPLC %IW0..%IW2 (Holding/Input Registers)."""

    feeder_min_voltage_milli_pu: int  # %IW0: e.g. 940 = 0.940 pu
    max_line_loading_pct_x10: int     # %IW1: e.g. 850 = 85.0%
    external_grid_power_kw: int       # %IW2: signed kW (stored as uint16 two's complement)


@dataclass(frozen=True)
class SupervisoryOutputs:
    """Outputs read from OpenPLC %QX0.0..%QX0.2 (coils) and %QW0..%QW1 (holding registers)."""

    load_shed_stage1: bool
    load_shed_stage2: bool
    pv_curtail: bool
    supervisory_action_code: int
    heartbeat_counter: int


def _to_uint16(val: int) -> int:
    return val & 0xFFFF


def _from_uint16(val: int) -> int:
    return val - 0x10000 if val >= 0x8000 else val


class OpenPLCModbusClient:
    """Bounded Modbus TCP client for OpenPLC Runtime v4."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 502,
        unit_id: int = 1,
        timeout_seconds: float = 3.0,
        input_register_base: int = 0,
        coil_base: int = 0,
        output_register_base: int = 0,
    ) -> None:
        self.host = host
        self.port = port
        self.unit_id = unit_id
        self.timeout_seconds = timeout_seconds
        self.input_register_base = input_register_base
        self.coil_base = coil_base
        self.output_register_base = output_register_base
        self._client = ModbusTcpClient(host=self.host, port=self.port, timeout=self.timeout_seconds)

    def connect(self) -> None:
        if not self._client.connect():
            raise ModbusBridgeError(f"Failed to connect to Modbus TCP endpoint {self.host}:{self.port}.")

    def close(self) -> None:
        self._client.close()

    def write_measurements(self, m: FeederMeasurements) -> None:
        values = [
            _to_uint16(m.feeder_min_voltage_milli_pu),
            _to_uint16(m.max_line_loading_pct_x10),
            _to_uint16(m.external_grid_power_kw),
        ]
        try:
            rr = self._client.write_registers(
                address=self.input_register_base,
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
                address=self.output_register_base,
                count=2,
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
            supervisory_action_code=_from_uint16(int(regs.registers[0])),
            heartbeat_counter=int(regs.registers[1]),
        )

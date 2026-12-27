#!/usr/bin/env python3
"""
Read/write the switching frequency and conduction mode of the TPS53819A
panel-power buck converter (U9 on kiss-masterboard) over PMBus/I2C.

FREQUENCY_CONFIG / MFR_SPECIFIC_03, command code 0xD3, R/W byte.
Only bits [2:0] (FS<2:0>) are defined; bits [7:3] are "don't care" per the
datasheet but are preserved on write via read-modify-write to be safe.

MODE_SOFT_START_CONFIG / MFR_SPECIFIC_02, command code 0xD2, R/W byte.
Bit 0 (CM) selects DCM (0, default) vs FCCM (1); bits [3:2] (SST, soft-start
time) and bit 1 (HICLOFF) are preserved on write via read-modify-write.
DCM lets the converter pulse-skip at light load, which droops the effective
switching frequency into the audible range and causes coil whine; FCCM holds
a fixed switching rate regardless of load.

Address on the LED Cube board's PMBus/I2C bus (shared with the IMU) is 0x10,
confirmed live: FREQUENCY_CONFIG read back as 0xb2 -> FS=010 -> 425 kHz,
which matches the datasheet's stated power-on default.

TPS53819A datasheet (SLUSB56B): Table 10 (section 7.6.10), Table 11 (section
7.6.11).
"""
import argparse
import sys

from smbus2 import SMBus

FREQUENCY_CONFIG_REG = 0xD3
MODE_SOFT_START_CONFIG_REG = 0xD2

# FS<2:0> -> switching frequency (kHz), per datasheet Table 11.
FS_TO_KHZ = {
    0b000: 275,
    0b001: 325,
    0b010: 425,  # TI default
    0b011: 525,
    0b100: 625,
    0b101: 750,
    0b110: 850,
    0b111: 1000,
}
KHZ_TO_FS = {khz: fs for fs, khz in FS_TO_KHZ.items()}

# CM bit -> conduction mode, per datasheet Table 10.
CM_TO_MODE = {0: "dcm", 1: "fccm"}
MODE_TO_CM = {mode: cm for cm, mode in CM_TO_MODE.items()}


def read_frequency(bus: SMBus, address: int) -> int:
    reg = bus.read_byte_data(address, FREQUENCY_CONFIG_REG)
    fs = reg & 0x07
    return FS_TO_KHZ[fs]


def write_frequency(bus: SMBus, address: int, khz: int) -> None:
    fs = KHZ_TO_FS[khz]
    reg = bus.read_byte_data(address, FREQUENCY_CONFIG_REG)
    reg = (reg & ~0x07) | fs
    bus.write_byte_data(address, FREQUENCY_CONFIG_REG, reg)


def read_mode(bus: SMBus, address: int) -> str:
    reg = bus.read_byte_data(address, MODE_SOFT_START_CONFIG_REG)
    cm = reg & 0x01
    return CM_TO_MODE[cm]


def write_mode(bus: SMBus, address: int, mode: str) -> None:
    cm = MODE_TO_CM[mode]
    reg = bus.read_byte_data(address, MODE_SOFT_START_CONFIG_REG)
    reg = (reg & ~0x01) | cm
    bus.write_byte_data(address, MODE_SOFT_START_CONFIG_REG, reg)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read or write the TPS53819A switching frequency (FREQUENCY_CONFIG) "
                    "and conduction mode (MODE_SOFT_START_CONFIG)."
    )
    parser.add_argument(
        "frequency_khz",
        type=int,
        nargs="?",
        help=f"switching frequency in kHz to set, one of: {sorted(FS_TO_KHZ.values())}",
    )
    parser.add_argument(
        "--mode", choices=sorted(MODE_TO_CM),
        help="conduction mode to set: dcm (default, pulse-skips at light load) "
             "or fccm (fixed frequency regardless of load, avoids light-load coil whine)",
    )
    parser.add_argument("--bus", type=int, default=1, help="I2C bus number (default: 1)")
    parser.add_argument(
        "--address", type=lambda x: int(x, 0), default=0x10,
        help="PMBus slave address (default: 0x10)",
    )
    parser.add_argument(
        "-y", "--yes", action="store_true",
        help="write without interactive confirmation",
    )
    args = parser.parse_args()

    if args.frequency_khz is not None and args.frequency_khz not in KHZ_TO_FS:
        valid = ", ".join(str(k) for k in sorted(KHZ_TO_FS))
        print(f"error: {args.frequency_khz} kHz is not a valid TPS53819A switching frequency. "
              f"Valid values: {valid}", file=sys.stderr)
        return 1

    with SMBus(args.bus) as bus:
        current_freq = read_frequency(bus, args.address)
        print(f"Current switching frequency: {current_freq} kHz")
        current_mode = read_mode(bus, args.address)
        print(f"Current conduction mode: {current_mode.upper()}")

        changes = []
        if args.frequency_khz is not None and args.frequency_khz != current_freq:
            changes.append(("frequency", args.frequency_khz))
        if args.mode is not None and args.mode != current_mode:
            changes.append(("mode", args.mode))

        if not changes:
            if args.frequency_khz is not None or args.mode is not None:
                print("Requested setting(s) match current values, nothing to do.")
            return 0

        if not args.yes:
            desc = ", ".join(
                f"frequency -> {v} kHz" if k == "frequency" else f"mode -> {v.upper()}"
                for k, v in changes
            )
            reply = input(f"Write {desc} to device at bus {args.bus} "
                           f"address {args.address:#04x}? [y/N] ")
            if reply.strip().lower() != "y":
                print("Aborted.")
                return 1

        ok = True
        for kind, value in changes:
            if kind == "frequency":
                write_frequency(bus, args.address, value)
                new = read_frequency(bus, args.address)
                print(f"New switching frequency: {new} kHz")
                if new != value:
                    print("warning: frequency readback does not match requested value", file=sys.stderr)
                    ok = False
            else:
                write_mode(bus, args.address, value)
                new = read_mode(bus, args.address)
                print(f"New conduction mode: {new.upper()}")
                if new != value:
                    print("warning: mode readback does not match requested value", file=sys.stderr)
                    ok = False

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

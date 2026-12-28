#!/usr/bin/env python3
"""Read-only status dump for the MAX17320 BMS on the LED Cube battery board.

Never writes to the chip. Usage:
    ./max17320_status.py            # one snapshot
    ./max17320_status.py -l 2       # refresh every 2 s (Ctrl-C to stop)
    ./max17320_status.py --bus 1
"""
import argparse
import ctypes
import fcntl
import os
import sys
import time

I2C_RDWR = 0x0707
I2C_M_RD = 0x0001
MAIN, NVM = 0x36, 0x0B  # registers < 0x100 at 0x36, >= 0x100 at 0x0B

PROT_BITS = ["Ship", "ResDFault", "ODCP (overdischarge curr)", "UVP (undervolt)",
             "TooHotD", "DieHot", "PermFail", "Imbalance", "PreqF", "Qovflw",
             "OCCP (overcharge curr)", "OVP (overvolt)", "TooColdC", "Full",
             "TooHotC", "ChgWDT"]
# ProtAlrt mirrors ProtStatus except bit 0 which is LDet instead of Ship
ALRT_BITS = ["LDet"] + PROT_BITS[1:]
STATUS_BITS = {15: "PA (protection alert)", 14: "Smx", 13: "Tmx", 12: "Vmx", 10: "Smn",
               9: "Tmn", 8: "Vmn", 7: "dSOCi", 6: "Imx", 2: "Imn", 1: "POR"}
BATT_BITS = {15: "PermFail", 14: "OVPF", 13: "OTPF", 12: "CFETFs", 11: "DFETFs",
             10: "FETFo", 9: "LDet", 8: "ChksumF/UVPF"}


class Msg(ctypes.Structure):  # struct i2c_msg
    _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16),
                ("len", ctypes.c_uint16), ("buf", ctypes.POINTER(ctypes.c_uint8))]


class Rdwr(ctypes.Structure):  # struct i2c_rdwr_ioctl_data
    _fields_ = [("msgs", ctypes.POINTER(Msg)), ("nmsgs", ctypes.c_uint32)]


class Chip:
    def __init__(self, bus):
        self.fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)

    def rd(self, reg):
        # One combined transfer: it also works while the kernel battery driver
        # owns the address, and cannot be split up by the driver's own reads.
        out = (ctypes.c_uint8 * 1)(reg & 0xFF)
        d = (ctypes.c_uint8 * 2)()
        addr = NVM if reg >= 0x100 else MAIN
        msgs = (Msg * 2)(Msg(addr, 0, 1, out), Msg(addr, I2C_M_RD, 2, d))
        fcntl.ioctl(self.fd, I2C_RDWR, Rdwr(msgs, 2))
        return d[0] | d[1] << 8


def s16(v):
    return v - 65536 if v & 0x8000 else v


def bits(v, names):
    return [names[i] for i in range(len(names)) if v >> i & 1]


def show(c):
    r = c.rd
    rsense_mohm = r(0x1CF) / 100.0  # nRSense LSB = 10 uOhm
    pack_cfg = r(0x1B5)
    ncells = (pack_cfg & 3) + 2
    cells = [r(a) * 78.125e-6 for a in (0xD8, 0xD7, 0xD6, 0xD5)][:ncells]
    batt, pckp = r(0xDA) * 0.3125e-3, r(0xDB) * 0.3125e-3
    cur_raw, avg_raw = r(0x1C), r(0x1D)
    st, prot, alrt = r(0x00), r(0xD9), r(0xAF)
    hp2, comm, nbs = r(0xF1), r(0x61), r(0x1A8)
    out = []
    out.append(time.strftime("=== MAX17320 %H:%M:%S ==="))
    out.append(f"config   : {ncells}S, thermistor channels={(pack_cfg >> 2) & 7}, "
               f"nPackCfg=0x{pack_cfg:04X}, Rsense={rsense_mohm:.2f} mOhm")
    out.append("cells    : " + "  ".join(f"{v:.3f}V" for v in cells) +
               f"   (spread {1000 * (max(cells) - min(cells)):.0f} mV)")
    out.append(f"pack     : Batt={batt:.2f}V  Pckp={pckp:.2f}V  Pckp-Batt={1000 * (pckp - batt):+.0f} mV"
               f"   {'CHARGER DETECTED' if pckp > batt + 0.08 else 'below detect threshold (needs Pckp > Batt+10..80mV)'}")
    if cur_raw == 0x8000:
        out.append("current  : INVALID (0x8000 = -full-scale, check CSP/CSN/shunt)")
    else:
        lsb = 1.5625e-6 / (rsense_mohm * 1e-3)  # A per LSB
        ma = s16(avg_raw) * lsb * 1000
        state = "CHARGING" if ma > 15 else "DISCHARGING" if ma < -15 else "idle"
        out.append(f"current  : {s16(cur_raw) * lsb * 1000:+.0f} mA   avg {ma:+.0f} mA   {state}")
    out.append(f"temp     : die {s16(r(0x34)) / 256:.1f} C   Temp reg {s16(r(0x1B)) / 256:.1f} C")
    out.append(f"gauge    : SOC {r(0x06) / 256:.1f}%   RepCap {r(0x05) * 5e-3 / rsense_mohm * 1000:.0f} mAh"
               f"   (needs nDesignCap to be meaningful)")
    out.append(f"FETs     : CHG={'ON' if hp2 & 1 else 'off'}  DIS={'ON' if hp2 >> 1 & 1 else 'off'}")
    out.append(f"ProtStat : 0x{prot:04X}  " + (", ".join(bits(prot, PROT_BITS)) or "no faults"))
    out.append(f"ProtAlrt : 0x{alrt:04X}  " + (", ".join(bits(alrt, ALRT_BITS)) or "none latched"))
    out.append(f"Status   : 0x{st:04X}  " + (", ".join(n for b, n in sorted(STATUS_BITS.items(), reverse=True)
                                                       if st >> b & 1) or "-"))
    out.append(f"nBattStat: 0x{nbs:04X}  " + (", ".join(n for b, n in BATT_BITS.items() if nbs >> b & 1) or "ok")
               + f"   nFaultLog=0x{r(0x1AE):04X}")
    out.append(f"CommStat : 0x{comm:04X}  write-protect={'on' if comm & 1 else 'OFF'}"
               f"{'  NVBusy' if comm & 2 else ''}{'  NVError' if comm & 4 else ''}")
    print("\n".join(out), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bus", type=int, default=1)
    ap.add_argument("-l", "--loop", type=float, metavar="SEC", help="repeat every SEC seconds")
    a = ap.parse_args()
    c = Chip(a.bus)
    try:
        while True:
            show(c)
            if not a.loop:
                break
            print()
            time.sleep(a.loop)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())

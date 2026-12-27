#!/usr/bin/env python3
"""
Toggle the Raspberry Pi between idle and 100% CPU load on all cores, on a
timer, so you can listen for coil whine that correlates with Pi power-rail
load transients (e.g. from U3/TPS56339DDC on RaspiPower.kicad_sch).
"""
import argparse
import multiprocessing
import time


def burn(end_time: float) -> None:
    x = 0.0
    while time.monotonic() < end_time:
        x = x * 1.0000001 + 1.0  # keep the core busy with floating point work


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--load-seconds", type=float, default=5.0, help="duration of 100%% load (default: 5)")
    parser.add_argument("--idle-seconds", type=float, default=5.0, help="duration of idle (default: 5)")
    parser.add_argument("--cycles", type=int, default=5, help="number of load/idle cycles (default: 5)")
    parser.add_argument("--cores", type=int, default=multiprocessing.cpu_count(),
                         help=f"number of cores to load (default: {multiprocessing.cpu_count()})")
    args = parser.parse_args()

    print(f"{args.cores} cores, {args.load_seconds}s load / {args.idle_seconds}s idle, {args.cycles} cycles")
    try:
        for cycle in range(1, args.cycles + 1):
            print(f"[{time.strftime('%H:%M:%S')}] cycle {cycle}/{args.cycles}: LOAD")
            end_time = time.monotonic() + args.load_seconds
            workers = [multiprocessing.Process(target=burn, args=(end_time,)) for _ in range(args.cores)]
            for w in workers:
                w.start()
            for w in workers:
                w.join()

            print(f"[{time.strftime('%H:%M:%S')}] cycle {cycle}/{args.cycles}: IDLE")
            time.sleep(args.idle_seconds)
    except KeyboardInterrupt:
        print("\nAborted.")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

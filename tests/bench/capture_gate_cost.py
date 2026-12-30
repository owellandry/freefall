"""Offline time & memory probe. Run *each* mode in a fresh process on both checkouts:
PYTHONPATH=/path/to/checkout/src python tests/bench/capture_gate_cost.py idle|churn
Reports CPU (not wall clock) per frame, and peak process RSS when the OS supplies it.
Does not capture the screen, encode JPEGs or perform input.
"""

import argparse
import json
import statistics
import sys
import time

from PIL import Image

from freefall.capture.gate import ChangeGate


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["idle", "churn"])
    mode = p.parse_args().mode
    a, b = (Image.new("RGB", (1280, 800), color) for color in ("white", "black"))
    gate = ChangeGate()
    gate.check(a, 0)
    times = []
    for i in range(1, 101):
        frame = b if mode == "churn" and i % 2 else a
        start = time.process_time_ns()
        gate.check(frame, i / 100)
        times.append((time.process_time_ns() - start) / 1e6)
    rss = None
    if sys.platform in ("linux", "darwin"):
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 if sys.platform == "darwin" else 1)
    print(
        json.dumps(
            dict(
                mode=mode,
                frames=len(times),
                cpu_p50_ms=round(statistics.median(times), 2),
                cpu_p95_ms=round(sorted(times)[94], 2),
                process_peak_rss_kib=rss,
            )
        )
    )


if __name__ == "__main__":
    main()

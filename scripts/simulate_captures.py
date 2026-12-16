"""Generate SIMULATED CSI captures so the evaluation can run without hardware.

These are not measurements. The room model below is simple and was written
by hand, so results on this data only show that the pipeline and eval script
work. They say nothing about how well the detector works in a real room.
Record real sessions (dashboard Record page or scripts/record_udp.py) and
evaluate those instead.

Model, per node:
  - a fixed multipath channel: 6 paths with random gain and delay, which
    gives each subcarrier its own amplitude
  - automatic gain control: every frame is scaled by a slowly drifting gain
    with occasional jumps, applied to all subcarriers at once
  - a person adds one more path. Walking moves it quickly (phase rotates at
    a few Hz, delay drifts); sitting still only moves it with breathing
    (about 0.25 Hz, small). How strongly a node sees the person depends on a
    random per-session "proximity"
  - thermal noise, int8 quantization, ~16 frames/s with jitter

Usage:
  python scripts/simulate_captures.py                 # full set -> data/simulated/
  python scripts/simulate_captures.py --sample        # one small file -> data/samples/
"""
import argparse
import cmath
import math
import os
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capture import write_capture  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_SUB = 64
FPS = 16.0
NODES = {1: "10.0.0.11", 2: "10.0.0.12", 3: "10.0.0.13"}
MAGIC_CSI = 0xC5110001

# Strength of the person's reflection, set by hand so the backend's motion
# metric lands near the few real readings in docs/RESEARCH.md: an empty room
# comes out around 0.04-0.08 (real: about 0.08) and someone sitting still
# around 0.1-0.25 depending on how close the node is (real: about 0.45 right
# next to a node). Nothing else in the model is fitted to real data.
WALK_AMP = 1.2
STILL_AMP = 1.6

# Each day replays as one continuous run, in this order, so the detector's
# empty-room baseline carries over between sessions the way it would live.
DAY_PLAN = [
    ("empty", 60), ("still", 60), ("walking", 60), ("enter_leave", 120),
    ("empty", 60), ("walking", 60), ("still", 60), ("enter_leave", 120),
]
DAYS = {"day1": {"seed": 101, "noise": 0.09, "agc_jump": 0.004},
        "day2": {"seed": 202, "noise": 0.10, "agc_jump": 0.008}}


class Node:
    def __init__(self, rng, noise, agc_jump):
        self.rng = rng
        self.paths = [(rng.uniform(0.2, 1.0), rng.uniform(0, 300e-9), rng.uniform(0, 2 * math.pi))
                      for _ in range(6)]
        self.rssi_base = rng.uniform(-62, -50)
        self.noise = noise
        self.agc_jump = agc_jump
        self.log_gain = 0.0
        self.seq = 0

    def frame(self, person):
        """person: None or dict(amp, tau, phase). Returns (iq bytes, rssi)."""
        rng = self.rng
        self.log_gain += rng.gauss(0, 0.01)
        if rng.random() < self.agc_jump:
            self.log_gain += rng.choice((-1, 1)) * rng.uniform(0.1, 0.3)
        self.log_gain = max(-0.5, min(0.5, self.log_gain))
        gain = math.exp(self.log_gain)

        iq = bytearray()
        power = 0.0
        for k in range(N_SUB):
            f = (k - N_SUB / 2) * 312.5e3
            h = sum(a * cmath.exp(-2j * math.pi * f * tau + 1j * ph) for a, tau, ph in self.paths)
            if person:
                h += person["amp"] * cmath.exp(-2j * math.pi * f * person["tau"] + 1j * person["phase"])
            power += abs(h) ** 2
            h = h * gain * 12 + complex(rng.gauss(0, self.noise * 12), rng.gauss(0, self.noise * 12))
            i = max(-127, min(127, round(h.real)))
            q = max(-127, min(127, round(h.imag)))
            iq += struct.pack("bb", i, q)
        rssi = round(self.rssi_base + 10 * math.log10(power / N_SUB) + rng.gauss(0, 1))
        self.seq += 1
        return iq, max(-127, min(-1, rssi))


def packet(node_id, n, iq, rssi):
    header = struct.pack("<IBBHIIbbH", MAGIC_CSI, node_id, 1, N_SUB, 2437, n.seq, rssi, -92, 0)
    return header + bytes(iq)


def person_state(kind, t, motion, rng):
    if kind == "walking":
        motion["phase"] += 2 * math.pi * motion["doppler"] / FPS
        motion["tau"] = max(5e-9, motion["tau"] + rng.gauss(0, 0.4e-9))
        if rng.random() < 0.02:
            motion["doppler"] = rng.uniform(1.5, 6.0) * rng.choice((-1, 1))
        return {"amp": WALK_AMP, "tau": motion["tau"], "phase": motion["phase"]}
    # sitting still: only breathing moves the reflection
    return {"amp": STILL_AMP, "tau": motion["tau"],
            "phase": motion["phase"] + 0.6 * math.sin(2 * math.pi * 0.25 * t)}


def simulate_session(kind, duration, nodes, rng):
    if kind == "enter_leave":
        occupied_kind = rng.choice(("walking", "still"))
        segments = [{"start": 0.0, "end": 30.0, "occupied": False},
                    {"start": 30.0, "end": duration - 30.0, "occupied": True},
                    {"start": duration - 30.0, "end": None, "occupied": False}]
    else:
        occupied_kind = kind
        segments = [{"start": 0.0, "end": None, "occupied": kind != "empty"}]

    proximity = {nid: rng.uniform(0.4, 1.2) for nid in nodes}
    motion = {nid: {"phase": rng.uniform(0, 6.3), "tau": rng.uniform(20e-9, 150e-9),
                    "doppler": rng.uniform(1.5, 6.0)} for nid in nodes}
    packets = []
    for nid, n in nodes.items():
        t = rng.uniform(0, 1 / FPS)
        while t < duration:
            occupied = next(s["occupied"] for s in segments
                            if s["start"] <= t < (duration if s["end"] is None else s["end"]))
            person = None
            if occupied:
                person = person_state(occupied_kind, t, motion[nid], rng)
                person["amp"] *= proximity[nid]
            iq, rssi = n.frame(person)
            packets.append((t, NODES[nid], packet(nid, n, iq, rssi)))
            t += (1 / FPS) * rng.uniform(0.7, 1.3)
    packets.sort(key=lambda p: p[0])
    return segments, packets


def main():
    ap = argparse.ArgumentParser(description="Generate simulated CSI captures (not real data).")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "simulated"))
    ap.add_argument("--sample", action="store_true",
                    help="write one 2-minute enter/leave session to data/samples/ instead")
    args = ap.parse_args()

    if args.sample:
        rng = random.Random(7)
        nodes = {nid: Node(rng, 0.09, 0.004) for nid in NODES}
        segments, packets = simulate_session("enter_leave", 120, nodes, rng)
        path = os.path.join(ROOT, "data", "samples", "simulated-enter_leave.jsonl.gz")
        write_capture(path, {"label": "enter_leave", "source": "simulated", "day": "sample",
                             "started": "simulated", "segments": segments}, packets)
        print(f"wrote {path} ({len(packets)} packets)")
        return

    for day, cfg in DAYS.items():
        rng = random.Random(cfg["seed"])
        nodes = {nid: Node(rng, cfg["noise"], cfg["agc_jump"]) for nid in NODES}
        for i, (kind, duration) in enumerate(DAY_PLAN):
            segments, packets = simulate_session(kind, duration, nodes, rng)
            path = os.path.join(args.out, day, f"{i:02d}-{kind}.jsonl.gz")
            write_capture(path, {"label": kind, "source": "simulated", "day": day,
                                 "started": f"{day}-{i:02d}", "segments": segments}, packets)
            print(f"wrote {path} ({len(packets)} packets)")


if __name__ == "__main__":
    main()

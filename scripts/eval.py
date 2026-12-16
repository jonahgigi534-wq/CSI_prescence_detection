"""Replay labeled captures through the presence detector and score it.

  python scripts/eval.py data/simulated            # simulated set
  python scripts/eval.py backend/data/captures     # your own recordings
  python scripts/eval.py data/captures --out docs/RESULTS.md

Each capture's packets go through backend/csi_bridge.py exactly as they
would arrive live. Captures from the same day are replayed in order through
one detector, so its empty-room baseline carries over between sessions like
it does when the backend is running.

Split: the last day is the test set and earlier days are used only to pick
thresholds for the two baselines (the detector itself has nothing to fit).
Every number in the table comes from test-day sessions, so no session,
and no day, appears in both. With a single day there's nothing held out;
the script says so in the output.

Baselines:
  mean-amplitude  the first version of the backend: average amplitude over
                  all subcarriers per frame, then its variation over the
                  same 60-frame window (std / mean)
  rssi-std        standard deviation of RSSI over 60 frames

Scoring is on a 0.25 s grid: at each tick, the latest decision vs. the
ground-truth segments in the capture header.
"""
import argparse
import asyncio
import contextlib
import io
import math
import os
import statistics
import struct
import sys
from collections import defaultdict, deque

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "backend"))
from capture import find_captures, occupied_at, read_capture  # noqa: E402
from csi_bridge import CSIBridge  # noqa: E402

MAGIC_CSI = 0xC5110001
TICK = 0.25
WINDOW = 60


def csi_summary(data):
    """(node_id, mean amplitude, rssi) for a raw CSI packet, else None."""
    if len(data) < 22 or struct.unpack_from("<I", data, 0)[0] != MAGIC_CSI:
        return None
    node_id = data[4]
    rssi = struct.unpack_from("b", data, 16)[0]
    iq = data[20:]
    n = len(iq) // 2
    if n == 0:
        return None
    amps = [math.hypot(*struct.unpack_from("bb", iq, 2 * i)) for i in range(n)]
    return node_id, sum(amps) / n, rssi


class Baselines:
    def __init__(self):
        self.amp = defaultdict(lambda: deque(maxlen=WINDOW))
        self.rssi = defaultdict(lambda: deque(maxlen=WINDOW))
        self.metric = {"mean-amplitude": defaultdict(float), "rssi-std": defaultdict(float)}

    def update(self, node_id, mean_amp, rssi):
        a, r = self.amp[node_id], self.rssi[node_id]
        a.append(mean_amp)
        r.append(rssi)
        if len(a) >= 10:
            mu = statistics.fmean(a)
            self.metric["mean-amplitude"][node_id] = statistics.pstdev(a) / mu if mu else 0.0
            self.metric["rssi-std"][node_id] = statistics.pstdev(r)

    def room(self, name):
        return max(self.metric[name].values(), default=0.0)


async def replay_day(sessions):
    """Returns one list of ticks per session: (t, truth, proposed, {baseline: metric})."""
    bridge = CSIBridge()
    base = Baselines()
    out = []
    for header, packets in sessions:
        duration = max((p[0] for p in packets), default=0.0)
        ticks = []
        next_tick = 0.0
        decision = any(n.presence for n in bridge.nodes.values())
        for t, node, data in packets:
            while next_tick <= t and next_tick < duration:
                truth = occupied_at(header, next_tick, duration)
                if truth is not None:
                    ticks.append((next_tick, truth, decision,
                                  {k: base.room(k) for k in base.metric}))
                next_tick += TICK
            await bridge._handle_udp(data, (node, 5005))
            s = csi_summary(data)
            if s:
                base.update(*s)
            decision = any(n.presence for n in bridge.nodes.values())
        out.append(ticks)
    return out


def score(sessions_ticks, predict):
    """predict(tick) -> bool. Returns a dict of metrics."""
    tp = fp = fn = tn = 0
    empty_s = 0.0
    false_alarms = 0
    detect, clear, missed = [], [], 0
    per_label = defaultdict(lambda: [0, 0])
    for label, ticks in sessions_ticks:
        prev_pred, prev_truth, change_at = False, None, None
        for tick in ticks:
            t, truth = tick[0], tick[1]
            pred = predict(tick)
            tp += pred and truth
            fp += pred and not truth
            fn += truth and not pred
            tn += not pred and not truth
            if not truth:
                empty_s += TICK
                if pred and not prev_pred:
                    false_alarms += 1
            if label != "enter_leave":
                per_label[label][0] += pred == truth
                per_label[label][1] += 1
            if prev_truth is not None and truth != prev_truth:
                if change_at is not None:
                    missed += 1          # previous change never caught up
                change_at = t
            if change_at is not None and pred == truth:
                (detect if truth else clear).append(t - change_at)
                change_at = None
            prev_pred, prev_truth = pred, truth
        if change_at is not None:
            missed += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": precision, "recall": recall, "f1": f1,
        "accuracy": (tp + tn) / max(1, tp + tn + fp + fn),
        "fa_per_hour": false_alarms / (empty_s / 3600) if empty_s else float("nan"),
        "detect_s": statistics.median(detect) if detect else float("nan"),
        "clear_s": statistics.median(clear) if clear else float("nan"),
        "missed": missed,
        "per_label": {k: v[0] / v[1] for k, v in per_label.items()},
    }


def best_threshold(sessions_ticks, name):
    values = sorted({tick[3][name] for _, ticks in sessions_ticks for tick in ticks})
    if not values:
        return 0.0
    candidates = [values[int(i * (len(values) - 1) / 200)] for i in range(201)]
    return max(candidates, key=lambda th: score(sessions_ticks, lambda tk: tk[3][name] > th)["f1"])


def fmt(x, pct=False):
    if isinstance(x, float) and math.isnan(x):
        return "n/a"
    return f"{100 * x:.1f}%" if pct else f"{x:.2f}"


def main():
    ap = argparse.ArgumentParser(description="Score presence detection on labeled captures.")
    ap.add_argument("paths", nargs="+", help="capture files or folders")
    ap.add_argument("--out", help="also write the report to this Markdown file")
    args = ap.parse_args()

    files = find_captures(args.paths)
    if not files:
        sys.exit(f"No captures found in {args.paths}. Run scripts/simulate_captures.py or record some.")
    by_day = defaultdict(list)
    sources = set()
    for f in files:
        header, packets = read_capture(f)
        sources.add(header.get("source", "?"))
        by_day[str(header.get("day", "?"))].append((header, packets, f))

    days = sorted(by_day)
    test_days = days[-1:]
    tune_days = days[:-1] or days
    results = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for day in days:
            sessions = sorted(by_day[day], key=lambda s: (str(s[0].get("started")), s[2]))
            ticks = asyncio.run(replay_day([(h, p) for h, p, _ in sessions]))
            results[day] = [(h["label"], tk) for (h, _, _), tk in zip(sessions, ticks)]

    tune = [s for d in tune_days for s in results[d]]
    test = [s for d in test_days for s in results[d]]
    thresholds = {name: best_threshold(tune, name) for name in ("mean-amplitude", "rssi-std")}
    rows = [("CSI variance detector (backend)", score(test, lambda tk: tk[2]))]
    for name, th in thresholds.items():
        rows.append((f"{name} baseline (threshold {th:.3f})",
                     score(test, lambda tk, n=name, th=th: tk[3][n] > th)))

    lines = []
    if "simulated" in sources:
        lines += ["> **These results are from SIMULATED captures** made by "
                  "`scripts/simulate_captures.py`, not from real hardware. They show the "
                  "evaluation runs end to end; they are not evidence of real-world accuracy.", ""]
    lines += [f"Data: {len(files)} captures from {', '.join(sorted(sources))}. "
              f"Test day: {', '.join(test_days)} ({len(test)} sessions). "
              f"Baseline thresholds tuned on: {', '.join(tune_days)}.", ""]
    if tune_days == test_days:
        lines += ["Only one day of data, so baseline thresholds were tuned on the test sessions. "
                  "Record a second day to get a held-out result.", ""]
    lines += ["| Method | Precision | Recall | F1 | False alarms / h (empty room) "
              "| Median time to detect (s) | Median time to clear (s) | Missed changes |",
              "|---|---|---|---|---|---|---|---|"]
    for name, m in rows:
        lines.append(f"| {name} | {fmt(m['precision'], True)} | {fmt(m['recall'], True)} | "
                     f"{fmt(m['f1'], True)} | {fmt(m['fa_per_hour'])} | {fmt(m['detect_s'])} | "
                     f"{fmt(m['clear_s'])} | {m['missed']} |")
    labels = sorted({k for _, m in rows for k in m["per_label"]})
    if labels:
        lines += ["", "Share of time each single-label session was classified correctly:", "",
                  "| Method | " + " | ".join(labels) + " |",
                  "|---|" + "---|" * len(labels)]
        for name, m in rows:
            lines.append(f"| {name} | " + " | ".join(fmt(m["per_label"].get(k, float('nan')), True)
                                                     for k in labels) + " |")
    report = "\n".join(lines)
    print(report)
    if args.out:
        with open(args.out, "w", encoding="utf8") as f:
            f.write("# Results\n\nGenerated by `python scripts/eval.py "
                    + " ".join(args.paths) + f" --out {args.out}`.\n\n" + report + "\n")
        print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()

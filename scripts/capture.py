"""Read and write CSI capture files.

A capture is a JSON-lines file (optionally gzipped). The first line is a
header, every line after it is one UDP packet exactly as a node sent it:

  {"format": "csi-capture/1", "label": "walking", "source": "dashboard",
   "day": "20261214", "started": "2026-12-14T19:02:11",
   "segments": [{"start": 0.0, "end": null, "occupied": true}]}
  {"t": 0.0612, "node": "192.168.1.31", "hex": "010011c501..."}

"segments" is the ground truth: whether anyone was in the room between
start and end (seconds from the start of the capture; end=null means the
end of the capture). "source" is "dashboard", "record_udp" or "simulated".
"""
import gzip
import json
import os
import sys

FORMAT = "csi-capture/1"


def _open(path, mode):
    if path.endswith(".gz"):
        return gzip.open(path, mode + "t", encoding="utf8")
    return open(path, mode, encoding="utf8")


def write_capture(path, header, packets):
    """packets: iterable of (t_seconds, node_addr, raw_bytes)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with _open(path, "w") as f:
        f.write(json.dumps({"format": FORMAT, **header}) + "\n")
        for t, node, data in packets:
            f.write(json.dumps({"t": round(t, 4), "node": node, "hex": data.hex()}) + "\n")


def read_capture(path):
    """Returns (header, [(t, node_addr, raw_bytes), ...])."""
    with _open(path, "r") as f:
        header = json.loads(f.readline())
        if header.get("format") != FORMAT:
            raise ValueError(f"{path}: not a {FORMAT} file")
        packets = []
        for line in f:
            if not line.strip():
                continue
            try:
                p = json.loads(line)
            except json.JSONDecodeError:
                # A crash mid-write leaves half a line at the very end. Anything
                # after it means the file is damaged, not just cut short.
                if f.read().strip():
                    raise
                print(f"{path}: ignoring an incomplete last line", file=sys.stderr)
                break
            packets.append((p["t"], p["node"], bytes.fromhex(p["hex"])))
    return header, packets


def find_captures(paths):
    """All capture files under the given files/folders, sorted by name."""
    found = []
    for p in paths:
        if os.path.isfile(p):
            found.append(p)
            continue
        for d, _, files in os.walk(p):
            found += [os.path.join(d, f) for f in files
                      if f.endswith(".jsonl") or f.endswith(".jsonl.gz")]
    return sorted(found)


def occupied_at(header, t, duration):
    """Ground truth at time t, or None if t isn't covered by a segment."""
    for seg in header["segments"]:
        end = duration if seg["end"] is None else seg["end"]
        if seg["start"] <= t < end:
            return bool(seg["occupied"])
    return None

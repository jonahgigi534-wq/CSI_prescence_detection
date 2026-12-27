"""Record raw UDP packets from the nodes into a labeled capture file.

Stop the backend first (both listen on UDP 5005). Then, for example:

  python scripts/record_udp.py --label enter_leave --minutes 3

Start with the room empty. Press Enter each time someone walks in or out;
those key presses become the ground-truth segments in the file. For a
session with one label the whole way through, pass --label empty, still or
walking and don't press anything.

Files go to data/captures/ (gitignored). Evaluate them with:

  python scripts/eval.py data/captures
"""
import argparse
import datetime
import os
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capture import write_capture  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def receive(sock, start, end):
    """Collect packets until end. Ctrl+C stops early and keeps what arrived."""
    packets = []
    try:
        while time.time() < end:
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            packets.append((time.time() - start, addr[0], data))
    except KeyboardInterrupt:
        print("Stopped early, saving what was recorded.")
    return packets


def main():
    ap = argparse.ArgumentParser(description="Record labeled CSI captures from the nodes.")
    ap.add_argument("--label", required=True, choices=("empty", "still", "walking", "enter_leave"))
    ap.add_argument("--minutes", type=float, default=1.0)
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "captures"))
    args = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", args.port))
    sock.settimeout(0.5)

    occupied = args.label in ("still", "walking")
    toggles = []
    start = time.time()

    def watch_keys():
        nonlocal occupied
        for _ in sys.stdin:
            occupied = not occupied
            toggles.append(round(time.time() - start, 3))
            print(f"  {toggles[-1]:7.1f}s  room is now {'OCCUPIED' if occupied else 'empty'}")

    if args.label == "enter_leave":
        print("Room should be empty now. Press Enter when someone enters or leaves.")
        threading.Thread(target=watch_keys, daemon=True).start()

    end = start + args.minutes * 60
    print(f"Recording '{args.label}' for {args.minutes} min on UDP {args.port}...")
    packets = receive(sock, start, end)
    duration = time.time() - start

    state = args.label in ("still", "walking")
    edges = [0.0] + toggles + [None]
    segments = []
    for a, b in zip(edges, edges[1:]):
        segments.append({"start": a, "end": b, "occupied": state})
        state = not state

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(args.out, f"{args.label}-{stamp}.jsonl.gz")
    write_capture(path, {"label": args.label, "source": "record_udp", "day": stamp[:8],
                         "started": datetime.datetime.fromtimestamp(start).isoformat(timespec="seconds"),
                         "segments": segments}, packets)
    print(f"Saved {len(packets)} packets ({duration:.0f} s) to {path}")
    if not packets:
        print("No packets arrived. Is the backend still running on this port, or are the nodes "
              "sending somewhere else?")


if __name__ == "__main__":
    main()

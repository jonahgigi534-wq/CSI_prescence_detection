"""Backend tests. Run from the repo root:  pytest

The detector tests feed simulated packets (scripts/simulate_captures.py)
through the real CSIBridge, so they check the code path, not real-world
accuracy.
"""
import asyncio
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "backend"), os.path.join(ROOT, "scripts")]

import database  # noqa: E402
import simulate_captures as sim  # noqa: E402
from capture import read_capture, occupied_at  # noqa: E402
from csi_bridge import CSIBridge  # noqa: E402


def replay(bridge, packets):
    """Feed packets in order; return [(t, room occupied?)] after each one."""
    async def run():
        out = []
        for t, node, data in packets:
            await bridge._handle_udp(data, (node, 5005))
            out.append((t, any(n.presence for n in bridge.nodes.values())))
        return out
    return asyncio.run(run())


@pytest.fixture
def room():
    rng = random.Random(1)
    nodes = {nid: sim.Node(rng, 0.09, 0.004) for nid in sim.NODES}
    return rng, nodes


def test_database_creates_its_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "data" / "history.db"))
    database.init_db()
    database.log_presence(True, 2, 0.5)
    rows = database.get_today_history()
    assert len(rows) == 1 and rows[0]["active_nodes"] == 2


def test_nodes_endpoint():
    from fastapi.testclient import TestClient
    import main
    r = TestClient(main.app).get("/api/v1/nodes")
    assert r.status_code == 200 and r.json() == {"nodes": []}


def test_empty_room_stays_empty(room, capsys):
    rng, nodes = room
    _, packets = sim.simulate_session("empty", 40, nodes, rng)
    states = replay(CSIBridge(), packets)
    assert not any(occ for _, occ in states)


def test_walking_is_detected_quickly(room, capsys):
    rng, nodes = room
    bridge = CSIBridge()
    replay(bridge, sim.simulate_session("empty", 30, nodes, rng)[1])
    states = replay(bridge, sim.simulate_session("walking", 10, nodes, rng)[1])
    first = next(t for t, occ in states if occ)
    assert first < 2.0


def test_person_stays_detected_for_a_minute(room, capsys):
    rng, nodes = room
    bridge = CSIBridge()
    replay(bridge, sim.simulate_session("empty", 30, nodes, rng)[1])
    states = replay(bridge, sim.simulate_session("walking", 60, nodes, rng)[1])
    late = [occ for t, occ in states if t > 45]
    assert sum(late) / len(late) > 0.9


def test_room_clears_after_a_long_stay(room, capsys):
    rng, nodes = room
    bridge = CSIBridge()
    replay(bridge, sim.simulate_session("empty", 30, nodes, rng)[1])
    replay(bridge, sim.simulate_session("walking", 60, nodes, rng)[1])
    states = replay(bridge, sim.simulate_session("empty", 30, nodes, rng)[1])
    late = [occ for t, occ in states if t > 10]
    assert not any(late)


def test_recording_writes_a_replayable_capture(tmp_path, room, capsys):
    rng, nodes = room
    bridge = CSIBridge()
    path = bridge.start_local_recording("walking", folder=str(tmp_path))
    _, packets = sim.simulate_session("walking", 5, nodes, rng)
    replay(bridge, packets)
    info = bridge.stop_local_recording()
    assert info["packets"] == len(packets) and info["file"] == path

    header, saved = read_capture(path)
    assert header["label"] == "walking" and header["source"] == "dashboard"
    assert [d for _, _, d in saved] == [d for _, _, d in packets]
    assert occupied_at(header, 1.0, 5.0) is True


def test_sample_capture_is_readable():
    path = os.path.join(ROOT, "data", "samples", "simulated-enter_leave.jsonl.gz")
    header, packets = read_capture(path)
    assert header["source"] == "simulated" and len(packets) > 1000
    assert occupied_at(header, 10, 120) is False and occupied_at(header, 60, 120) is True

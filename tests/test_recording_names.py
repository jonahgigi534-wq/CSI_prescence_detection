"""Recordings must never overwrite each other."""
from capture import find_captures
from csi_bridge import CSIBridge


def test_back_to_back_recordings_get_their_own_files(tmp_path):
    bridge = CSIBridge()
    paths = [bridge.start_local_recording("empty", folder=str(tmp_path)) for _ in range(3)]
    bridge.stop_local_recording()
    assert len(set(paths)) == 3
    assert find_captures([str(tmp_path)]) == sorted(paths)

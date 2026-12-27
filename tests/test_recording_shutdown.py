"""A capture in progress must survive the backend shutting down."""
import asyncio

from capture import read_capture
from csi_bridge import CSIBridge


def test_stop_saves_the_recording_in_progress(tmp_path):
    bridge = CSIBridge()
    path = bridge.start_local_recording("walking", folder=str(tmp_path))
    asyncio.run(bridge._handle_udp(b"\x00\x01\x02\x03", ("10.0.0.11", 5005)))

    bridge.stop()

    header, packets = read_capture(path)
    assert header["label"] == "walking"
    assert [data for _, _, data in packets] == [b"\x00\x01\x02\x03"]
    assert bridge.stop_local_recording() == {"file": None, "packets": 0}

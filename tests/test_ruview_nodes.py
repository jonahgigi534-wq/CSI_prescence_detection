"""Merging a RuView server's node list."""
from csi_bridge import CSIBridge


def test_online_node_is_not_treated_as_a_person():
    bridge = CSIBridge()
    bridge._merge_ruview_nodes([{"node_id": 1, "status": "active", "rssi": -55}])
    assert bridge.nodes[1].is_active
    assert bridge.nodes[1].rssi == -55
    assert bridge.nodes[1].presence is False


def test_reported_presence_is_kept():
    bridge = CSIBridge()
    bridge._merge_ruview_nodes([{"id": 2, "status": "active", "presence": True}])
    assert bridge.nodes[2].presence is True

"""Home Assistant-style events from a RuView server."""
from csi_bridge import CSIBridge


def event(entity_id, state):
    return {"type": "event", "event": {
        "event_type": "state_changed",
        "data": {"entity_id": entity_id, "new_state": {"state": state}}}}


def test_unrelated_entities_are_ignored():
    assert CSIBridge()._parse_ha_event(event("light.desk", "on")) is None


def test_presence_event_updates_a_copy():
    bridge = CSIBridge()
    before = bridge.get_latest()
    after = bridge._parse_ha_event(event("binary_sensor.room_presence", "on"))
    assert after["classification"]["is_occupied"] is True
    assert before["classification"]["is_occupied"] is False

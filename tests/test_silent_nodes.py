"""The room must not stay occupied after the nodes stop sending."""
import asyncio
import time

from csi_bridge import CSIBridge, NodeState


def occupied_bridge():
    bridge = CSIBridge()
    node = NodeState(1)
    node.presence = True
    node.last_update = time.time()
    bridge.nodes[1] = node
    asyncio.run(bridge._broadcast(bridge._build_sensing_update()))
    assert bridge.get_latest()["classification"]["is_occupied"] is True
    return bridge, node


def test_room_clears_when_every_node_goes_silent():
    bridge, node = occupied_bridge()
    node.last_update = time.time() - 60
    asyncio.run(bridge._clear_if_nodes_silent())
    latest = bridge.get_latest()
    assert latest["classification"]["is_occupied"] is False
    assert latest["persons"] == []


def test_room_stays_occupied_while_a_node_is_active():
    bridge, _ = occupied_bridge()
    asyncio.run(bridge._clear_if_nodes_silent())
    assert bridge.get_latest()["classification"]["is_occupied"] is True


def test_messages_from_ruview_are_left_alone():
    bridge, node = occupied_bridge()
    node.last_update = time.time() - 60
    message = {"type": "sensing_update", "classification": {"is_occupied": True}}
    asyncio.run(bridge._broadcast(message))
    asyncio.run(bridge._clear_if_nodes_silent())
    assert bridge.get_latest() is message


def test_starting_the_bridge_starts_the_check(monkeypatch):
    bridge, node = occupied_bridge()
    node.last_update = time.time() - 60

    async def no_ruview():
        pass

    monkeypatch.setattr(bridge, "_run_loop", no_ruview)

    async def run():
        await bridge.start()
        await asyncio.sleep(0.05)
        bridge.running = False
        for task in bridge._tasks:
            task.cancel()

    asyncio.run(run())
    assert bridge.get_latest()["classification"]["is_occupied"] is False

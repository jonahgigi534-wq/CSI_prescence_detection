"""UDP packets are held until they've been handled."""
import asyncio

from csi_bridge import CSIBridge


def test_packets_are_referenced_until_handled(monkeypatch):
    async def run():
        bridge = CSIBridge()
        release = asyncio.Event()
        handled = []

        async def handle(data, addr):
            await release.wait()
            handled.append(data)

        monkeypatch.setattr(bridge, "_handle_udp", handle)
        loop = asyncio.get_running_loop()
        protocols = []

        async def fake_endpoint(factory, local_addr):
            protocols.append(factory())

        monkeypatch.setattr(loop, "create_datagram_endpoint", fake_endpoint, raising=False)
        await bridge.start_udp_receiver(port=0)
        protocol = protocols[0]
        protocol.datagram_received(b"one", ("10.0.0.11", 5005))
        protocol.datagram_received(b"two", ("10.0.0.11", 5005))
        assert len(protocol.tasks) == 2

        release.set()
        await asyncio.gather(*protocol.tasks)
        await asyncio.sleep(0)
        assert handled == [b"one", b"two"] and not protocol.tasks

    asyncio.run(run())

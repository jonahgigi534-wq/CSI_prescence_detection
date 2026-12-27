"""The command-line recorder's receive loop."""
import socket
import time

from record_udp import receive


class FakeSocket:
    def __init__(self, *events):
        self.events = list(events)

    def recvfrom(self, size):
        event = self.events.pop(0)
        if isinstance(event, BaseException):
            raise event
        return event, ("10.0.0.11", 5005)


def test_ctrl_c_keeps_the_packets_received_so_far(capsys):
    now = time.time()
    sock = FakeSocket(b"one", socket.timeout(), b"two", KeyboardInterrupt())
    packets = receive(sock, now, now + 60)
    assert [(node, data) for _, node, data in packets] == [("10.0.0.11", b"one"), ("10.0.0.11", b"two")]
    assert "Stopped early" in capsys.readouterr().out


def test_nothing_is_read_after_the_end_time():
    now = time.time()
    assert receive(FakeSocket(), now - 10, now - 1) == []

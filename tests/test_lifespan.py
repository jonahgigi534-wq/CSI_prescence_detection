"""Startup and shutdown order of the API."""
from fastapi.testclient import TestClient

import main


def test_services_start_and_stop_with_the_app(monkeypatch):
    calls = []

    async def start():
        calls.append("bridge.start")

    async def start_udp(port):
        calls.append(f"udp {port}")

    monkeypatch.setattr(main, "init_db", lambda: calls.append("init_db"))
    monkeypatch.setattr(main.logger_instance, "start", lambda: calls.append("logger.start"))
    monkeypatch.setattr(main.logger_instance, "stop", lambda: calls.append("logger.stop"))
    monkeypatch.setattr(main.bridge, "start", start)
    monkeypatch.setattr(main.bridge, "start_udp_receiver", start_udp)
    monkeypatch.setattr(main.bridge, "stop", lambda: calls.append("bridge.stop"))

    with TestClient(main.app):
        assert calls == ["init_db", "logger.start", "bridge.start", "udp 5005"]
    assert calls[4:] == ["logger.stop", "bridge.stop"]

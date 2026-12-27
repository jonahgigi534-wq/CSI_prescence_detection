"""Other websites must not be able to read presence data or control recording."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import main
from origin_guard import is_local_origin

OTHER_SITE = {"Origin": "https://example.com"}
DASHBOARD = {"Origin": "http://localhost:5173"}
OTHER_DEVICE = {"Origin": "http://192.168.1.20:8080"}


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.mark.parametrize("origin, expected", [
    ("http://localhost:5173", True), ("http://127.0.0.1:4173", True),
    ("http://192.168.1.20:5173", True), ("http://[::1]:5173", True),
    ("https://example.com", False), ("http://localhost.example.com", False),
    ("http://8.8.8.8", False), ("null", False), ("http://[bad", False),
])
def test_local_origins(origin, expected):
    assert is_local_origin(origin) is expected


def test_other_sites_cannot_read_or_record(client, monkeypatch):
    calls = []
    monkeypatch.setattr(main.bridge, "start_local_recording", calls.append)
    monkeypatch.setattr(main.bridge, "stop_local_recording", lambda: calls.append("stop"))
    assert client.get("/api/v1/nodes", headers=OTHER_SITE).status_code == 403
    assert client.post("/api/v1/recording/start", content='{"id": "empty"}',
                       headers={**OTHER_SITE, "Content-Type": "text/plain"}).status_code == 403
    assert client.post("/api/v1/recording/stop", headers=OTHER_SITE).status_code == 403
    assert calls == []


def test_other_sites_cannot_open_the_websocket(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/sensing", headers=OTHER_SITE):
            pass


@pytest.mark.parametrize("headers", [DASHBOARD, {}])
def test_dashboard_and_scripts_still_work(client, headers):
    assert client.get("/api/v1/nodes", headers=headers).status_code == 200
    with client.websocket_connect("/ws/sensing", headers=headers) as ws:
        assert ws.receive_json()["type"] == "sensing_update"


def test_devices_on_the_network_can_read_responses(client):
    r = client.get("/api/v1/nodes", headers=OTHER_DEVICE)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-origin" not in client.get("/api/v1/nodes", headers=OTHER_SITE).headers

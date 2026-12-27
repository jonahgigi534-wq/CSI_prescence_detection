"""Other websites must not be able to read the presence API."""
import pytest
from fastapi.testclient import TestClient

import main


@pytest.mark.parametrize("origin, allowed", [
    ("http://localhost:5173", "http://localhost:5173"),
    ("https://example.com", None),
])
def test_only_the_dashboard_origin_is_allowed(origin, allowed):
    r = TestClient(main.app).get("/api/v1/nodes", headers={"Origin": origin})
    assert r.headers.get("access-control-allow-origin") == allowed

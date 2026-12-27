"""Reading captures that were cut short."""
import json

import pytest

from capture import read_capture, write_capture

HEADER = {"label": "empty", "segments": [{"start": 0.0, "end": None, "occupied": False}]}
PACKETS = [(0.1, "10.0.0.11", b"\x01"), (0.2, "10.0.0.12", b"\x02")]


@pytest.fixture
def path(tmp_path):
    p = tmp_path / "empty.jsonl"
    write_capture(str(p), HEADER, PACKETS)
    return p


def test_incomplete_last_line_is_ignored(path, capsys):
    with open(path, "a", encoding="utf8") as f:
        f.write('{"t": 0.3, "node": "10.0.0')
    assert read_capture(str(path))[1] == PACKETS
    assert "incomplete last line" in capsys.readouterr().err


def test_damage_in_the_middle_is_still_an_error(path):
    with open(path, "a", encoding="utf8") as f:
        f.write('{"t": 0.3, "no\n{"t": 0.4, "node": "10.0.0.11", "hex": "03"}\n')
    with pytest.raises(json.JSONDecodeError):
        read_capture(str(path))

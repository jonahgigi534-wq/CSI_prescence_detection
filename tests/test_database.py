"""Reading today's history."""
from datetime import datetime, time, timedelta

import pytest

import database


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "history.db"))
    database.init_db()


def add(timestamp):
    conn = database.get_db()
    conn.execute("INSERT INTO presence_logs (timestamp, is_occupied, active_nodes, motion_level)"
                 " VALUES (?, 1, 1, 0.5)", (timestamp.isoformat(),))
    conn.commit()
    conn.close()


def test_only_today_is_returned_in_order(db):
    midnight = datetime.combine(datetime.now().date(), time())
    last = midnight + timedelta(hours=23, minutes=59, seconds=59, microseconds=5)
    for timestamp in (last, midnight - timedelta(seconds=1), midnight, midnight + timedelta(days=1)):
        add(timestamp)
    assert [r["timestamp"] for r in database.get_today_history()] == [
        midnight.isoformat(), last.isoformat()]


def test_history_has_a_timestamp_index_and_init_is_repeatable(db):
    database.init_db()
    conn = database.get_db()
    names = [r["name"] for r in conn.execute("PRAGMA index_list(presence_logs)")]
    conn.close()
    assert "idx_presence_logs_timestamp" in names

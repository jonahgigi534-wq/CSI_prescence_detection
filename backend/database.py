import sqlite3
import os
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'history.db')

def get_db():
    # data/ is gitignored, so it doesn't exist on a fresh clone
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    # Table to store raw presence events
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS presence_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            is_occupied BOOLEAN NOT NULL,
            active_nodes INTEGER NOT NULL,
            motion_level REAL
        )
    ''')
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_presence_logs_timestamp
        ON presence_logs (timestamp)
    ''')
    conn.commit()
    conn.close()

def log_presence(is_occupied, active_nodes, motion_level):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO presence_logs (timestamp, is_occupied, active_nodes, motion_level)
        VALUES (?, ?, ?, ?)
    ''', (datetime.now().isoformat(), is_occupied, active_nodes, motion_level))
    conn.commit()
    conn.close()

def get_today_history():
    conn = get_db()
    cursor = conn.cursor()
    # ISO timestamps sort as text, so a range can use the index (LIKE can't)
    today = datetime.now().date()
    tomorrow = today + timedelta(days=1)
    cursor.execute('''
        SELECT timestamp, is_occupied, active_nodes, motion_level
        FROM presence_logs
        WHERE timestamp >= ? AND timestamp < ?
        ORDER BY timestamp ASC
    ''', (today.isoformat(), tomorrow.isoformat()))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

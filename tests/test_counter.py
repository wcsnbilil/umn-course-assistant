import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.counter import day_key, incr  # noqa: E402


def test_day_key_has_only_date():
    assert day_key(date(2026, 12, 9)) == "q:2026-12-09"


def test_local_counter_increments(tmp_path):
    db = tmp_path / "c.db"
    assert incr(db_path=db) == 1
    assert incr(db_path=db) == 2
    rows = sqlite3.connect(db).execute("SELECT * FROM counts").fetchall()
    assert rows == [(day_key(), 2)]  # 只有日期和次数，没有别的列

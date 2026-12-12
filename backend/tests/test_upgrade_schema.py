"""A database created by v1 (no model/method columns) is upgraded in place, and old rows read as v1."""
from sqlalchemy import create_engine, text

from app.database import upgrade_schema


def test_upgrade_adds_columns_once(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE predictions (id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, cleaned_text TEXT,"
                       " is_sarcastic BOOLEAN, probability FLOAT, tokens JSON, important_words JSON, created_at DATETIME)"))
        c.execute(text("INSERT INTO predictions (id, user_id, text) VALUES (1, 1, 'old')"))
    upgrade_schema(eng)
    upgrade_schema(eng)  # idempotent
    with eng.connect() as c:
        assert c.execute(text("SELECT model, method FROM predictions WHERE id = 1")).one() == ("v1", None)

"""Rows saved before v2 (no model/method columns, tokens as {word, attention}) must still load."""
from datetime import datetime, timezone

from app.schemas import HistoryItem


def test_v1_history_row_is_readable():
    row = dict(id=1, text="t", cleaned_text="t", is_sarcastic=True, probability=0.9,
               tokens=[{"word": "t", "attention": 1.0}], important_words=["t"], model="v1", method=None,
               created_at=datetime.now(timezone.utc))
    item = HistoryItem.model_validate(row)
    assert item.tokens[0].score == 1.0
    assert item.method == "attention"

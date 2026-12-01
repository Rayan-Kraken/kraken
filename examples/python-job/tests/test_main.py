from app.main import summarize


def test_summarize():
    assert summarize([{"id": "1", "value": "10"}]) == {"rows": 1, "columns": ["id", "value"]}

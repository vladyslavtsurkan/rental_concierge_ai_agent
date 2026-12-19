import json

from concierge.services.ingestion.rejects import RejectLog


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_log_holds_reason_and_key_only(tmp_path):
    path = tmp_path / "out" / "listings.jsonl"  # folder is created
    with RejectLog(path) as log:
        log.add(3, "price:value_error", {"id": "42"})
    assert read(path) == [{"row": 3, "reason": "price:value_error", "key": {"id": "42"}}]


def test_long_key_values_are_cut(tmp_path):
    path = tmp_path / "log.jsonl"
    with RejectLog(path) as log:
        log.add(1, "x", {"id": "9" * 500})
    assert len(read(path)[0]["key"]["id"]) == 40


def test_lines_per_reason_are_capped_and_summarised(tmp_path):
    path = tmp_path / "log.jsonl"
    with RejectLog(path, max_lines_per_reason=2) as log:
        for n in range(5):
            log.add(n, "listing_not_loaded", {"id": str(n)})
        log.add(9, "other", {"id": "9"})
        assert log.total == 6
    lines = read(path)
    assert len([r for r in lines if r.get("reason") == "listing_not_loaded"]) == 3  # 2 + summary
    assert {"summary": True, "reason": "listing_not_loaded", "total": 5, "logged": 2} in lines
    assert not any(r.get("summary") and r["reason"] == "other" for r in lines)


def test_file_is_rewritten_not_appended(tmp_path):
    path = tmp_path / "log.jsonl"
    for _ in range(2):
        with RejectLog(path) as log:
            log.add(1, "x", {"id": "1"})
    assert len(read(path)) == 1

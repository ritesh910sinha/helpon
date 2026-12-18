from evaluation.metrics import hit_rate, mrr


def test_metrics():
    assert hit_rate(["a", "b"], ["b"]) == 1.0
    assert mrr(["a", "b"], ["b"]) == 0.5


def test_golden_dataset_is_valid_jsonl():
    import json
    from pathlib import Path
    rows = [json.loads(line) for line in Path("evaluation/datasets/golden.jsonl").read_text().splitlines() if line.strip()]
    assert rows and all("question" in r and "expected_sources" in r and "type" in r for r in rows)

import json
from types import SimpleNamespace

import evaluation.judge as judge
import evaluation.run_eval as run_eval


def test_run_eval_reports_by_type_and_compares_baseline(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run_eval, "RESULTS", tmp_path)
    (tmp_path / "baseline.json").write_text(json.dumps({"summary": {"mode": "plain", "hit_rate": 0.1, "mrr": 0.1,
                                                                     "by_type": {"sku": {"hit_rate": 0.0, "mrr": 0.0}}}}))
    monkeypatch.setattr(run_eval, "make_retrieve",
                        lambda mode: (lambda q: (["magento:product:WS07", "magento:cms_page:customer-service"], None)))
    summary = run_eval.main(["--mode", "full"])
    assert summary["by_type"]["sku"]["hit_rate"] == 0.5           # WS07 hit, 24-MB04 miss
    assert summary["unanswerable_skipped"] == 2
    out = capsys.readouterr().out
    assert "vs baseline (plain)" in out and "MISS [sku] Tell me about 24-MB04" in out


def test_judge_passes_declines_for_unanswerable(tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "RESULTS", tmp_path)
    monkeypatch.setattr(judge, "load_rows", lambda: [
        {"type": "unanswerable", "question": "Laptops?", "expected_sources": []},
        {"type": "product", "question": "Backpack material?", "expected_sources": ["x"]}])

    class Chain:
        def __init__(self, use_live=False):
            pass

        def answer(self, q):
            return SimpleNamespace(answer="We don't sell laptops." if "Laptop" in q else "Nylon [1]",
                                   sources=[SimpleNamespace(text="Material: Nylon")], timings={"total_ms": 5})

    class Judge:
        def __init__(self, *a):
            pass

        def complete_json(self, messages, max_tokens=200):
            declined = "don't sell" in messages[0]["content"]
            return {"faithful": 5, "relevant": 5, "correct": None, "declined": declined}

    import helpon.generation.llm as llm_mod
    import helpon.generation.rag_chain as chain_mod
    monkeypatch.setattr(chain_mod, "RAGChain", Chain)
    monkeypatch.setattr(llm_mod, "LLMClient", Judge)
    summary = judge.main([])
    assert summary["pass_rate"] == 1.0 and summary["unanswerable_declined"] == 1

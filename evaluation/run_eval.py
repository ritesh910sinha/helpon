"""Retrieval evaluation: did the right chunks come back?

Modes (compare them to see what each technique adds):
  full   query understanding (filters) + hybrid search     <- what the chatbot really does
  plain  the raw question, dense search only, no filters    <- the "before" baseline

Results go to evaluation/results/latest.json; if baseline.json exists, the difference is printed.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from evaluation.metrics import hit_rate, mrr

DATASET = Path(__file__).parent / "datasets" / "golden.jsonl"
RESULTS = Path(__file__).parent / "results"


def _avg(items: list[dict], key: str) -> float:
    return round(sum(i[key] for i in items) / len(items), 3) if items else 0.0


def load_rows() -> list[dict]:
    return [json.loads(line) for line in DATASET.read_text().splitlines() if line.strip()]


def make_retrieve(mode: str):
    from helpon.core.config import get_settings
    from helpon.generation.rag_chain import RAGChain
    from helpon.retrieval.retriever import Retriever

    if mode == "plain":
        cfg = {**get_settings().section("retrieval"), "hybrid": False}
        retriever = Retriever(cfg=cfg)
        return lambda q: ([r.source for r in retriever.retrieve(q).results], None)
    chain = RAGChain(use_live=False)

    def full(q: str):
        plan, result = chain.retrieve(q)
        return [r.source for r in result.results], plan
    return full


def main(argv: list[str] | None = None) -> dict:
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["full", "plain"], default="full")
    args = p.parse_args(argv)
    retrieve = make_retrieve(args.mode)

    scored, unanswerable = [], []
    for row in load_rows():
        if not row.get("expected_sources"):
            unanswerable.append(row["question"])   # judged by evaluate_answers.py instead
            continue
        sources, plan = retrieve(row["question"])
        scored.append({
            "type": row.get("type", "other"), "question": row["question"],
            "hit_rate": hit_rate(sources, row["expected_sources"]),
            "mrr": mrr(sources, row["expected_sources"]),
            "retrieved": sources[:5],
            "filters": plan.filters.describe() if plan and plan.filters else "",
        })

    by_type = defaultdict(list)
    for s in scored:
        by_type[s["type"]].append(s)
    summary = {
        "mode": args.mode, "n": len(scored),
        "hit_rate": _avg(scored, "hit_rate"), "mrr": _avg(scored, "mrr"),
        "by_type": {t: {"n": len(v), "hit_rate": _avg(v, "hit_rate"), "mrr": _avg(v, "mrr")}
                    for t, v in sorted(by_type.items())},
        "unanswerable_skipped": len(unanswerable),
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "latest.json").write_text(json.dumps({"summary": summary, "rows": scored}, indent=2))
    print(json.dumps(summary, indent=2))

    baseline = RESULTS / "baseline.json"
    if baseline.exists():
        base = json.loads(baseline.read_text())["summary"]
        print(f"\nvs baseline ({base.get('mode', '?')}): "
              f"hit_rate {base['hit_rate']} -> {summary['hit_rate']}, "
              f"mrr {base['mrr']} -> {summary['mrr']}")
        for t, v in summary["by_type"].items():
            b = base.get("by_type", {}).get(t)
            if b:
                print(f"  {t:<12} hit_rate {b['hit_rate']} -> {v['hit_rate']}   mrr {b['mrr']} -> {v['mrr']}")
    for s in scored:
        if s["hit_rate"] == 0:
            print(f"MISS [{s['type']}] {s['question']}  ->  got {s['retrieved'][:3]}  "
                  f"filters: {s['filters']}")
    return summary

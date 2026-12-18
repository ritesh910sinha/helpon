"""Answer-quality evaluation with an LLM judge.

For each golden question the chatbot answers, then a judge model scores:
  faithful (1-5): every product/price/color/size/policy claim is supported by the retrieved context
  relevant (1-5): the answer addresses the question
  correct  (1-5): matches expected_answer (only when the row has one)
  declined (bool): the answer says it could not find / does not have it
Unanswerable rows (no expected_sources) pass when the bot declines instead of inventing.

Tip: judge with a stronger model than the one answering (--judge-model gpt-4o): a model
grading its own answers is biased.
"""
import argparse
import json
from pathlib import Path

from evaluation.run_eval import RESULTS, load_rows

JUDGE_PROMPT = """You grade an AI shopping assistant's answer. Be strict.
Return JSON only: {{"faithful": 1-5, "relevant": 1-5, "correct": 1-5 or null, "declined": true/false, "notes": "short"}}

- faithful: every product, price, color, size, stock and policy claim in ANSWER is supported by CONTEXT
  (5 = fully supported, 1 = invented facts). If the answer only declines, faithful = 5.
- relevant: ANSWER addresses QUESTION (5 = fully).
- correct: compare with REFERENCE if given, otherwise null.
- declined: ANSWER says it could not find, does not sell, or does not know what was asked.

CONTEXT:
{context}

QUESTION: {question}
REFERENCE: {reference}
ANSWER: {answer}
JSON:"""


def main(argv: list[str] | None = None) -> dict:
    from helpon.core.config import get_settings
    from helpon.generation.llm import LLMClient
    from helpon.generation.rag_chain import RAGChain

    p = argparse.ArgumentParser()
    p.add_argument("--judge-model", default=None, help="defaults to LLM_MODEL from .env")
    p.add_argument("--live", action="store_true", help="include live Magento price/stock (less reproducible)")
    args = p.parse_args(argv)

    s = get_settings()
    judge = LLMClient(args.judge_model or s.llm_model, s.openai_api_key, 0.0, 400)
    chain = RAGChain(use_live=args.live)

    rows_out = []
    for row in load_rows():
        result = chain.answer(row["question"])
        context = "\n\n".join(f"[{i + 1}] {d.text}" for i, d in enumerate(result.sources))[:12000]
        grade = judge.complete_json([{"role": "user", "content": JUDGE_PROMPT.format(
            context=context or "(empty)", question=row["question"],
            reference=row.get("expected_answer") or "(none)", answer=result.answer)}], max_tokens=200)
        unanswerable = not row.get("expected_sources")
        passed = bool(grade.get("declined")) if unanswerable else (
            (grade.get("faithful") or 0) >= 4 and (grade.get("relevant") or 0) >= 4)
        rows_out.append({"type": row.get("type", "other"), "question": row["question"],
                         "answer": result.answer, "grade": grade, "passed": passed,
                         "timings": result.timings})
        print(f"{'PASS' if passed else 'FAIL'} [{row.get('type', 'other')}] {row['question']}  {grade}")

    answerable = [r for r in rows_out if r["type"] != "unanswerable"]

    def avg(key: str) -> float | None:
        vals = [r["grade"].get(key) for r in answerable if isinstance(r["grade"].get(key), (int, float))]
        return round(sum(vals) / len(vals), 2) if vals else None

    summary = {
        "n": len(rows_out), "pass_rate": round(sum(r["passed"] for r in rows_out) / max(len(rows_out), 1), 3),
        "faithful_avg": avg("faithful"), "relevant_avg": avg("relevant"), "correct_avg": avg("correct"),
        "unanswerable_declined": sum(r["passed"] for r in rows_out if r["type"] == "unanswerable"),
        "unanswerable_total": sum(1 for r in rows_out if r["type"] == "unanswerable"),
        "avg_total_ms": int(sum(r["timings"].get("total_ms", 0) for r in rows_out) / max(len(rows_out), 1)),
    }
    RESULTS.mkdir(exist_ok=True)
    Path(RESULTS / "answers_latest.json").write_text(json.dumps({"summary": summary, "rows": rows_out},
                                                                indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2))
    return summary

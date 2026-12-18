# Evaluation

## Golden dataset

`evaluation/datasets/golden.jsonl`, one question per line:

```json
{"type": "attribute", "question": "Do we have a white tee in size M for women?",
 "expected_sources": ["magento:product:WS07", "magento:product:WS09"],
 "expected_answer": "optional reference answer"}
```

- `type` groups results (policy, product, attribute, sku, company, unanswerable…).
- `expected_sources`: chunks that *should* be retrieved; a hit means at least one is in the top results.
  Find them in the Qdrant dashboard (payload `source`).
- Unanswerable questions have `"expected_sources": []`; they pass when the bot declines.

Aim for 30–50 real questions (support emails, search logs), including vague wording and typos.

## Retrieval

```bash
make eval-plain && make baseline   # "before": raw question, dense search, no filters
make eval                          # "after": query understanding + filters + hybrid search
```

Prints hit rate and MRR per question type, the change against the baseline, and every miss with what
was retrieved instead and which filters were used.

## Answers

`make eval-answers` answers every question and lets a judge model score faithfulness (claims supported by
the retrieved context), relevance, correctness against `expected_answer`, and whether unanswerable
questions were declined. Use a stronger judge than the answering model:
`python scripts/evaluate_answers.py --judge-model gpt-4o`.

Results: `evaluation/results/latest.json`, `answers_latest.json`; `baseline.json` is the one to commit.

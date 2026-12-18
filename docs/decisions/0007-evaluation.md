# Evaluate retrieval by question type, answers with a judge

## Context
Judging quality by trying a few questions in Postman can't show whether a change helped overall.

## Decision
A golden dataset with a type per question. Retrieval: hit rate and MRR per type, in `plain` and `full`
modes, compared against a saved baseline. Answers: an LLM judge for faithfulness, relevance,
correctness and refusals.

## Consequences
+ every change has a measurable effect per question type; + the plain-vs-full comparison shows
what filters and hybrid search add. − small datasets are noisy; the judge has its own biases.

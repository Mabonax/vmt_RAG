# Semantic answer evaluation and calibration

This layer adds an optional Ollama semantic judge to the deterministic answer
metrics. It evaluates each human-decomposed factual claim against the evidence
attached to that claim's citation IDs. The judge returns one of four labels:
`supported`, `unsupported`, `contradicted`, or `uncertain`.

## Evidence requirements

Each source in an answer-evaluation JSONL record may include an `evidence`
field containing the exact retrieved passage supplied to the answer model.
Claim `citation_ids` select which passages the judge may consider. The judge
does not perform retrieval and receives no tools. If a claim has no citations,
the result is `uncertain` without making a model call. Missing evidence text
is not silently replaced with another source.

## Run the semantic judge

```python
from vmt_intelligence.engines.answer_evaluation import load_answer_cases
from vmt_intelligence.engines.semantic_evaluation import (
    OllamaSemanticJudge, evaluate_semantic_support,
)
from vmt_intelligence.models.ollama_client import OllamaClient

cases = load_answer_cases("eval/answer_quality_smoke.jsonl")
judge = OllamaSemanticJudge(OllamaClient(), model="YOUR_INSTALLED_JUDGE_MODEL")
report = evaluate_semantic_support(cases, judge)
print(report["accuracy"], report["macro_f1"])
```

The judge uses temperature zero and a strict JSON response contract. Invalid
JSON, labels or citation IDs fail closed. Temperature zero improves repeatability
but does not guarantee deterministic or correct semantic judgements.

## Gold dataset

`eval/answer_quality_smoke.jsonl` is a small, synthetic smoke/calibration
fixture with examples from all four labels. It contains no organisational
records. Its size is intentionally insufficient to establish model quality or
generalise to institutional documents. Replace or supplement it with a
permission-safe, representative set of real retrieved passages and independently
reviewed claim labels before drawing operational conclusions.

## Calibration metrics

The report includes accuracy, macro-F1, per-label precision/recall/F1 and a
confusion matrix against the human support labels. Inspect false-supported
predictions especially carefully. Keep a held-out test set separate from any
examples used to tune the prompt or select a judge model. Report class counts
and dataset version with every evaluation.

A model that agrees with this fixture has not been validated for production.
Human labels are the reference for calibration; the model judge is an
experimental measurement aid, not ground truth. This evaluator does not
establish answer completeness, source authenticity, legal correctness or
factual truth outside the evaluated evidence.

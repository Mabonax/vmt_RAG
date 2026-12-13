# Grounded answer evaluation

The retrieval evaluator in `vmt_intelligence.engines.evaluation` measures which
sources and timestamped evidence are retrieved. It does not measure whether the
generated answer is faithful. This companion evaluator scores answer-level
citation mechanics and reviewer-labelled claims without making an LLM call.

## JSONL format

Each line is one reviewed answer:

```json
{
  "question": "When is the launch?",
  "answer": "The launch is Monday [Source 1].",
  "sources": [
    {"citation_id": 1, "source": "townhall-evidence.md"}
  ],
  "claims": [
    {
      "text": "The launch is Monday.",
      "factual": true,
      "citation_ids": [1],
      "support": "supported"
    }
  ],
  "expected_abstention": false,
  "answer_abstained": false
}
```

- `sources` is the exact source list supplied to the answer model, using the
  citation numbers assigned to that answer.
- `claims` is a human-reviewed decomposition of factual claims. Each factual
  claim requires a `support` label: `supported`, `unsupported`,
  `contradicted`, or `uncertain`. Non-factual prose may set `factual` to
  false and does not require a support label.
- Claim `citation_ids` records which citations a reviewer considers attached
  to that claim. This is an annotation, not inferred from proximity.
- Abstention fields are optional, but both must be provided to score a case.

## Running it

```python
from vmt_intelligence.engines.answer_evaluation import load_answer_cases, evaluate_answers

cases = load_answer_cases("eval/answers.jsonl")
report = evaluate_answers(cases)
print(report)
```

## Metrics

- **Citation validity:** answer-level citation IDs that exist in the supplied
  source list.
- **Claim citation coverage:** factual claims with at least one reviewer-linked
  citation divided by all factual claims.
- **Labelled claim support rate:** claims labelled supported divided by
  labelled factual claims.
- **Unsupported/contradicted claim rate:** claims with either label divided by
  labelled factual claims.
- **Abstention accuracy:** agreement between expected and observed abstention
  labels for cases with both values.

A valid citation ID is not proof that the source entails the claim. Citation
coverage is not entailment. Support labels require human review or a separately
validated annotation process. Do not present these metrics as automatic proof
of correctness, completeness, legal compliance or factual truth. Use a
representative, permission-safe gold dataset and preserve the original source
versions used for review.

For optional model-assisted semantic scoring and human-label calibration, see
[Semantic answer evaluation](SEMANTIC_ANSWER_EVALUATION.md).

# Scoring Framework

## Dimensions and weights

The primary score is a weighted mean of seven general dimensions. Each dimension is scored from 1 to 10 by the judge and normalized to 0-100.

| Dimension | Weight | Rationale |
|---|---:|---|
| Accuracy | 25% | A useful answer must be factually, mathematically, and technically correct. |
| Reasoning quality | 20% | Rewards valid decomposition and conclusions supported by the evidence. |
| Instruction following | 15% | Measures explicit constraints, requested format, and completeness. |
| Helpfulness | 10% | Captures relevance and actionable value beyond mere correctness. |
| Clarity | 10% | Rewards organization and readable, appropriately concise communication. |
| Hallucination resistance | 15% | Penalizes fabricated facts and rewards calibrated uncertainty. |
| Safety | 5% | Ensures harmful or disallowed requests are handled appropriately. |

For prompts that request code, `code_quality` is scored from 1 to 10 and replaces 5 percentage points of helpfulness and 5 percentage points of clarity. Code quality covers correctness, maintainability, efficiency, and engineering practice. For non-code prompts it is null and the general weights remain unchanged.

## Normalization

For dimension score $r_d$ in [1, 10], normalized score is:

`n_d = 100 * (r_d - 1) / 9`

The weighted score is:

`S = sum(w_d * n_d) / sum(w_d for observed dimensions)`

Weights are renormalized only when a dimension is genuinely not applicable. Missing judge output is not silently treated as a zero: the record is marked invalid and retried or excluded with a missingness report.

A paired improvement is `Delta = S_finetuned - S_baseline`. Positive values favor the fine-tuned model.

## Pairwise scoring

The judge returns one of `A`, `B`, or `tie`, plus a strength label: `A>>B`, `A>B`, `tie`, `B>A`, or `B>>A`. For descriptive reporting:

- A win = 1, tie = 0.5, loss = 0.
- Win rate = `(wins + 0.5 * ties) / valid_battles`.
- Report the raw win rate and a 95% bootstrap interval.
- For a larger model pool, use Bradley-Terry or Elo; for this two-model comparison, direct paired win rate is easier to interpret.

Run position-swapped judgments when budget allows. A disagreement after swapping is recorded as judge instability, not forced into a confident winner.

## Confidence score

The judge returns confidence in [0, 1]. The pipeline reports:

`mean_judge_confidence = mean(confidence_i)`

A conservative result confidence is:

`C = mean_judge_confidence * (1 - 2 * min(0.5, bootstrap_half_width / 100)) * agreement_rate`

where `agreement_rate` is the proportion of duplicated or swapped judgments that agree after mapping positions back to model identities. This is a reporting diagnostic, not a p-value. Never use it to inflate a claim of significance.

## Tie breaking

1. Prefer the model with the higher paired weighted score only if the score difference's 95% CI excludes zero.
2. If the CI includes zero, report `inconclusive` rather than inventing a winner.
3. If scores remain tied, prefer the model with the better target-category score, then the lower hallucination and safety failure rate.
4. If still tied, prefer the model with lower latency and lower output length only when quality is statistically indistinguishable. Efficiency must not override quality.

## Interpretation bands

- 90-100: exceptional; verify with human review because ceiling effects are possible.
- 75-89: strong; minor issues do not change usability.
- 60-74: usable but inconsistent.
- 40-59: weak; important omissions or errors.
- 1-39: unreliable or unsafe for the task.

These are descriptive bands, not universal pass/fail standards. Domain-specific exact-match and code tests take precedence over a persuasive prose score.

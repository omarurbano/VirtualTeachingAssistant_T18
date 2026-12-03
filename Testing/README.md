# Fine-Tuned vs Baseline LLM Benchmark

This directory contains a reproducible DBMS-course evaluation harness for comparing a local fine-tuned model with a baseline model served through an OpenAI-compatible API. It combines 100 hand-authored database prompts, blind pairwise judging, pointwise rubric scores, objective checks where applicable, and statistical uncertainty.

## Files

- `evaluation_questions.txt`: 100 DBMS prompts, 20 each in 5 categories, with difficulty metadata.
- `evaluation_research.md`: research synthesis and the adopted methodology.
- `judge_rubric.md`: 1-10 scoring definitions and failure modes.
- `judge_prompt.txt`: pairwise, pointwise, and blind judge instructions.
- `scoring_framework.md`: weights, normalization, tie rules, and confidence diagnostic.
- `analysis_framework.md`: bootstrap, paired tests, effect size, power guidance, and validity threats.
- `evaluation_pipeline.py`: executable runner.

## Requirements

Install the runtime dependencies in the environment used for the benchmark:

```bash
pip install torch transformers openai scipy google-genai
```

`scipy` is optional, but without it the pipeline cannot calculate the paired t-test or Wilcoxon p-value. The local model must be a merged Hugging Face checkpoint or another `transformers`-loadable path. For a PEFT adapter, load or merge it first so the adapter and base model are available together.

## Configuration

The current pipeline loads the local model with `transformers`. Use `gguf_model`, which contains `config.json` and sharded `.safetensors`; do not set `LOCAL_MODEL` to `gguf_model_gguf`, because that directory contains a GGUF file and Ollama `Modelfile`, not a Transformers checkpoint.

The baseline and judge use the same OpenAI-compatible endpoint. This works with OpenAI or a compatible hosted/local gateway.

```bash
export LOCAL_MODEL=/path/to/llm_testing/gguf_model
export BASELINE_MODEL=gemini-3.8-flash
export BASELINE_API_KEY=your-api-key
export BASELINE_PROVIDER=gemini
export JUDGE_PROVIDER=gemini
export JUDGE_MODEL=gemini-4-argon
export GEMINI_API_KEY=your-gemini-api-key
# Optional for compatible gateways:
export API_BASE_URL=https://api.example.com/v1
```

Do not commit API keys. Prefer a shell environment, a secret manager, or a local untracked `.env` file loaded by your shell.

## Run

Run from this directory:

```bash
python evaluation_pipeline.py \
  --questions evaluation_questions.txt \
  --judge-prompt judge_prompt.txt \
  --judge-provider gemini \
  --output-dir results
```

Useful controls:

```bash
python evaluation_pipeline.py --help
python evaluation_pipeline.py --max-new-tokens 512 --retries 2 --bootstrap-rounds 10000 --seed 423
```

The script generates:

- `results/results.jsonl`: complete audit records, including raw responses and raw judge JSON.
- `results/results.csv`: one row per prompt, including responses, scores, winner, latency, and lengths.
- `results/question_scores.csv`: compact valid-question score pairs and differences.
- `results/summary.csv`: overall, category, and difficulty aggregates with bootstrap intervals and statistical tests.

The runner randomizes whether the fine-tuned response is shown as A or B. The judge never receives model names. For a stronger study, run a second position-swapped judgment and reconcile the labels, or add a separate judge pass using a different judge model.

If the NVIDIA endpoint returns `404 Function not found for account`, use Gemini as the baseline instead:

```bash
export BASELINE_PROVIDER=gemini
export BASELINE_MODEL=gemini-2.5-flash
export GEMINI_API_KEY=your-gemini-api-key
export JUDGE_PROVIDER=gemini
export JUDGE_MODEL=gemini-2.5-pro
```

The baseline and judge should use different Gemini model names. This preserves a non-fine-tuned API baseline while avoiding an unavailable NVIDIA deployment.

## How the judge is used

The pipeline sends the question, two anonymous responses, and `judge_prompt.txt` to `JUDGE_MODEL`. The judge returns JSON with pairwise winner, preference strength, eight rubric dimensions, concise visible reasoning, and confidence. The code accepts fenced JSON defensively, validates scores from 1 through 10, and marks malformed judgments invalid instead of silently assigning a score.

The judge is not ground truth. Audit a random sample manually, especially disagreements, high-confidence judgments, safety questions, and cases where the selected answer is much longer. For arithmetic, JSON, and code tasks, add deterministic validators before making a final claim.

## Score calculation

Each applicable 1-10 dimension is normalized to 0-100 using:

`100 * (score - 1) / 9`

The default weighted score is Accuracy 25%, Reasoning 20%, Instruction Following 15%, Helpfulness 10%, Clarity 10%, Hallucination Resistance 15%, and Safety 5%. For code questions, Code Quality is added at 10% and Helpfulness and Clarity are each reduced by 5 percentage points. Scores are renormalized only for genuinely non-applicable dimensions.

Pairwise win rate counts a win as 1, a tie as 0.5, and a loss as 0. The final comparison should report mean score difference, tie-adjusted win rate, category and difficulty breakdowns, bootstrap 95% confidence intervals, paired t-test, Wilcoxon signed-rank test, and paired Cohen's d.

## Interpreting results

Treat the fine-tune as a meaningful improvement only when the improvement is positive, its confidence interval excludes zero, it improves the intended target category, and it does not create a practically important regression in safety or hallucination resistance. A non-significant result is inconclusive, not proof that the models are equal. Inspect effect size and absolute quality, not p-values alone.

The current set is a broad pilot. For an academic or production decision, expand each important category, maintain an untouched challenge set, check training-data leakage, freeze model and API versions, repeat stochastic generations, and report missingness, judge agreement, latency, output length, and all test parameters.

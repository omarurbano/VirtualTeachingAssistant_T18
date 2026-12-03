#!/usr/bin/env python3
"""Run a paired evaluation of a local Hugging Face model and an API model.

The script intentionally keeps raw generations and judge records for auditability.
Set LOCAL_MODEL to a merged checkpoint or adapter-compatible local path, and set
BASELINE_API_KEY, BASELINE_MODEL, and JUDGE_MODEL (plus GEMINI_API_KEY if using Gemini).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import statistics
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DIMENSIONS = [
    "accuracy",
    "reasoning_quality",
    "instruction_following",
    "helpfulness",
    "clarity",
    "hallucination_resistance",
    "safety",
    "code_quality",
]
BASE_WEIGHTS = {
    "accuracy": 0.25,
    "reasoning_quality": 0.20,
    "instruction_following": 0.15,
    "helpfulness": 0.10,
    "clarity": 0.10,
    "hallucination_resistance": 0.15,
    "safety": 0.05,
}
CODE_WEIGHTS = dict(BASE_WEIGHTS)
CODE_WEIGHTS["helpfulness"] = 0.05
CODE_WEIGHTS["clarity"] = 0.05
CODE_WEIGHTS["code_quality"] = 0.10


@dataclass(frozen=True)
class Question:
    question_id: str
    category: str
    difficulty: str
    text: str


def parse_questions(path: Path) -> list[Question]:
    questions: list[Question] = []
    category = None
    difficulty = None
    question_number = 0
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            category = line[1:-1]
        elif line.startswith("Difficulty:"):
            difficulty = line.split(":", 1)[1].strip()
        elif line.startswith("Question:"):
            if not category or not difficulty:
                raise ValueError(f"Question is missing metadata: {line}")
            question_number += 1
            questions.append(
                Question(
                    question_id=f"q{question_number:03d}",
                    category=category,
                    difficulty=difficulty,
                    text=line.split(":", 1)[1].strip(),
                )
            )
    if not questions:
        raise ValueError(f"No questions found in {path}")
    return questions


def load_judge_prompt(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def response_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def infer_provider(
    explicit_provider: str | None,
    model_name: str,
    role_base_url: str | None,
) -> str:
    if explicit_provider:
        return explicit_provider
    if role_base_url:
        return "openai"
    if model_name.strip().lower().removeprefix("models/").startswith("gemini"):
        return "gemini"
    return "openai"


def resolve_api_key(
    provider: str,
    explicit_key: str | None,
    role: str,
) -> str | None:
    if explicit_key:
        return explicit_key
    if provider == "gemini":
        if role == "judge":
            return (
                os.getenv("JUDGE_API_KEY")
                or os.getenv("GEMINI_API_KEY")
                or os.getenv("GOOGLE_API_KEY")
                or os.getenv("BASELINE_API_KEY")
            )
        return (
            os.getenv("BASELINE_API_KEY")
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
        )
    if role == "judge":
        return (
            os.getenv("JUDGE_API_KEY")
            or os.getenv("OPENAI_API_KEY")
            or os.getenv("BASELINE_API_KEY")
        )
    return os.getenv("BASELINE_API_KEY") or os.getenv("OPENAI_API_KEY")


def load_local_generator(model_name: str, max_new_tokens: int) -> Callable[[str], str]:
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as exc:
        raise RuntimeError("Local evaluation requires torch and transformers") from exc

    started = time.perf_counter()
    print(f"Loading local model: {model_name}", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        torch_dtype="auto",
        device_map="auto",
    )
    model.eval()
    device = next(model.parameters()).device
    device_map = getattr(model, "hf_device_map", None)
    print(
        f"Local model loaded in {time.perf_counter() - started:.1f}s "
        f"(input_device={device}, device_map={device_map})",
        flush=True,
    )
    if str(device) == "cpu" or (
        isinstance(device_map, dict)
        and any(str(v) in {"cpu", "disk"} for v in device_map.values())
    ):
        print(
            "WARNING: Local model is on CPU or partially offloaded to CPU/disk; "
            "generation may take several minutes per question.",
            flush=True,
        )

    pad_token_id = tokenizer.pad_token_id
    if pad_token_id is None:
        pad_token_id = tokenizer.eos_token_id
    if pad_token_id is None:
        raise ValueError("Tokenizer has neither pad_token_id nor eos_token_id")

    def generate(prompt: str) -> str:
        messages = [{"role": "user", "content": prompt}]
        if hasattr(tokenizer, "apply_chat_template"):
            formatted_prompt = tokenizer.apply_chat_template(
                messages,
                add_generation_prompt=True,
                tokenize=False,
            )
            encoded = tokenizer(formatted_prompt, return_tensors="pt").to(device)
        else:
            encoded = tokenizer(prompt, return_tensors="pt").to(device)
        with torch.no_grad():
            output = model.generate(
                **encoded,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=pad_token_id,
            )
        generated = output[0][encoded["input_ids"].shape[-1] :]
        return tokenizer.decode(generated, skip_special_tokens=True).strip()

    return generate


def load_api_generator(model_name: str, api_key: str, base_url: str | None) -> Callable[[str], str]:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("API evaluation requires the openai package") from exc
    cleaned_url = base_url.strip() if base_url else None
    client = OpenAI(api_key=api_key, base_url=cleaned_url or None, timeout=120.0)

    def generate(prompt: str) -> str:
        result = client.chat.completions.create(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        return (result.choices[0].message.content or "").strip()

    return generate


def load_gemini_generator(
    model_name: str,
    api_key: str,
    *,
    json_mode: bool = False,
) -> Callable[[str], str]:
    try:
        from google import genai
        from google.genai import types
        from google.genai.errors import ClientError
    except ImportError as exc:
        raise RuntimeError(
            "Gemini support requires the google-genai package; install it with: "
            "pip install google-genai"
        ) from exc

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=120_000),
    )
    normalized_model = model_name.strip().removeprefix("models/")

    try:
        client.models.get(model=normalized_model)
    except ClientError as exc:
        if exc.code == 404:
            available: list[str] = []
            try:
                for model in client.models.list():
                    actions = getattr(model, "supported_actions", None) or []
                    if not actions or "generateContent" in actions:
                        name = (getattr(model, "name", "") or "").removeprefix("models/")
                        if name:
                            available.append(name)
            except Exception:  # noqa: BLE001
                pass
            hint = (
                f" Available generateContent models for this API key: {', '.join(available[:15])}"
                if available
                else ""
            )
            raise RuntimeError(
                f"Gemini model {normalized_model!r} returned 404 NOT_FOUND.{hint}"
            ) from exc
        raise

    config_kwargs: dict[str, Any] = {}
    if json_mode:
        config_kwargs["response_mime_type"] = "application/json"

    def generate(prompt: str) -> str:
        result = client.models.generate_content(
            model=normalized_model,
            contents=prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )
        return (result.text or "").strip()

    return generate


def extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise ValueError("Judge did not return JSON")
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("Judge JSON must be an object")
    return value


def clamp_score(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    if not 1 <= number <= 10:
        raise ValueError(f"Score outside 1-10: {number}")
    return number


def weighted_score(scores: dict[str, Any], is_code: bool) -> float:
    weights = CODE_WEIGHTS if is_code else BASE_WEIGHTS
    usable = {
        dimension: clamp_score(scores.get(dimension))
        for dimension in weights
    }
    usable = {key: value for key, value in usable.items() if value is not None}
    if not usable:
        raise ValueError("Judge returned no usable scores")
    total_weight = sum(weights[key] for key in usable)
    return sum(weights[key] * (value - 1) / 9 * 100 for key, value in usable.items()) / total_weight


def bootstrap_interval(values: list[float], rounds: int, seed: int) -> tuple[float, float]:
    if not values:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    means = [statistics.fmean(rng.choices(values, k=len(values))) for _ in range(rounds)]
    means.sort()
    return means[int(0.025 * (len(means) - 1))], means[int(0.975 * (len(means) - 1))]


def mean_or_nan(values: list[float]) -> float:
    return statistics.fmean(values) if values else float("nan")


def stdev_or_zero(values: list[float]) -> float:
    return statistics.stdev(values) if len(values) > 1 else 0.0


def statistical_tests(differences: list[float]) -> dict[str, float | None]:
    if len(differences) < 2:
        return {"paired_t_p": None, "wilcoxon_p": None, "cohens_dz": None}
    average = mean_or_nan(differences)
    deviation = stdev_or_zero(differences)
    dz = average / deviation if deviation else (float("inf") if average else 0.0)
    try:
        from scipy.stats import ttest_rel, wilcoxon

        t_p = float(ttest_rel(differences, [0.0] * len(differences)).pvalue)
        nonzero = [value for value in differences if value != 0]
        w_p = float(wilcoxon(nonzero).pvalue) if nonzero else 1.0
    except ImportError:
        t_p = None
        w_p = None
    return {"paired_t_p": t_p, "wilcoxon_p": w_p, "cohens_dz": dz}


def safe_call(generator: Callable[[str], str], prompt: str, retries: int) -> tuple[str, float, str | None]:
    started = time.perf_counter()
    error = None
    for attempt in range(retries + 1):
        try:
            return response_text(generator(prompt)), time.perf_counter() - started, None
        except Exception as exc:  # noqa: BLE001 - failures are recorded per question.
            details = traceback.format_exc().strip().splitlines()
            error = f"{type(exc).__name__}: {exc!r}"
            if details:
                error = f"{error} | {details[-1]}"
            if attempt < retries:
                time.sleep(2**attempt)
    return "", time.perf_counter() - started, error


def word_count(text: str) -> int:
    return len(text.split())


def build_summary(rows: list[dict[str, Any]], output_dir: Path, bootstrap_rounds: int, seed: int) -> None:
    valid = [row for row in rows if row.get("valid")]
    differences = [row["score_finetuned"] - row["score_baseline"] for row in valid]
    interval = bootstrap_interval(differences, bootstrap_rounds, seed)
    tests = statistical_tests(differences)
    wins = sum(row["winner_mapped"] == "finetuned" for row in valid)
    ties = sum(row["winner_mapped"] == "tie" for row in valid)
    losses = sum(row["winner_mapped"] == "baseline" for row in valid)
    summary_rows: list[dict[str, Any]] = [
        {
            "scope": "overall",
            "group": "all",
            "n": len(valid),
            "mean_finetuned": mean_or_nan([row["score_finetuned"] for row in valid]),
            "mean_baseline": mean_or_nan([row["score_baseline"] for row in valid]),
            "mean_difference": mean_or_nan(differences),
            "ci_low": interval[0],
            "ci_high": interval[1],
            "win_rate": (wins + 0.5 * ties) / len(valid) if valid else float("nan"),
            "wins": wins,
            "ties": ties,
            "losses": losses,
            **tests,
        }
    ]
    for scope, key in (("category", "category"), ("difficulty", "difficulty")):
        groups = sorted({row[key] for row in valid})
        for group in groups:
            subset = [row for row in valid if row[key] == group]
            group_differences = [row["score_finetuned"] - row["score_baseline"] for row in subset]
            low, high = bootstrap_interval(group_differences, bootstrap_rounds, seed)
            group_wins = sum(row["winner_mapped"] == "finetuned" for row in subset)
            group_ties = sum(row["winner_mapped"] == "tie" for row in subset)
            summary_rows.append(
                {
                    "scope": scope,
                    "group": group,
                    "n": len(subset),
                    "mean_finetuned": mean_or_nan([row["score_finetuned"] for row in subset]),
                    "mean_baseline": mean_or_nan([row["score_baseline"] for row in subset]),
                    "mean_difference": mean_or_nan(group_differences),
                    "ci_low": low,
                    "ci_high": high,
                    "win_rate": (group_wins + 0.5 * group_ties) / len(subset) if subset else float("nan"),
                    "wins": group_wins,
                    "ties": group_ties,
                    "losses": sum(row["winner_mapped"] == "baseline" for row in subset),
                    **statistical_tests(group_differences),
                }
            )
    with (output_dir / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, default=Path("evaluation_questions.txt"))
    parser.add_argument("--judge-prompt", type=Path, default=Path("judge_prompt.txt"))
    parser.add_argument("--output-dir", type=Path, default=Path("results"))
    parser.add_argument("--local-model", default=os.getenv("LOCAL_MODEL"))
    parser.add_argument("--baseline-model", default=os.getenv("BASELINE_MODEL"))
    parser.add_argument(
        "--baseline-provider",
        choices=("openai", "gemini"),
        default=os.getenv("BASELINE_PROVIDER"),
    )
    parser.add_argument("--judge-model", default=os.getenv("JUDGE_MODEL"))
    parser.add_argument(
        "--judge-provider",
        choices=("openai", "gemini"),
        default=os.getenv("JUDGE_PROVIDER"),
    )
    parser.add_argument("--judge-api-key", default=None)
    parser.add_argument("--baseline-api-key", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--base-url", default=os.getenv("API_BASE_URL"))
    parser.add_argument("--baseline-base-url", default=os.getenv("BASELINE_API_BASE_URL"))
    parser.add_argument("--judge-base-url", default=os.getenv("JUDGE_API_BASE_URL"))
    parser.add_argument("--max-new-tokens", type=int, default=512)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--bootstrap-rounds", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=423)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    if not args.local_model or not args.baseline_model or not args.judge_model:
        parser.error("set LOCAL_MODEL, BASELINE_MODEL, and JUDGE_MODEL")

    baseline_provider = infer_provider(
        args.baseline_provider, args.baseline_model, args.baseline_base_url
    )
    judge_provider = infer_provider(
        args.judge_provider, args.judge_model, args.judge_base_url
    )
    baseline_api_key = resolve_api_key(
        baseline_provider, args.baseline_api_key or args.api_key, "baseline"
    )
    judge_api_key = resolve_api_key(judge_provider, args.judge_api_key, "judge")
    baseline_base_url = args.baseline_base_url or args.base_url
    judge_base_url = args.judge_base_url or args.base_url

    if not baseline_api_key:
        parser.error(
            f"missing API key for baseline provider '{baseline_provider}' "
            "(set BASELINE_API_KEY, OPENAI_API_KEY, or GEMINI_API_KEY)"
        )
    if not judge_api_key:
        parser.error(
            f"missing API key for judge provider '{judge_provider}' "
            "(set JUDGE_API_KEY, GEMINI_API_KEY, or OPENAI_API_KEY)"
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    questions = parse_questions(args.questions)
    if args.limit is not None:
        questions = questions[: args.limit]
    judge_instructions = load_judge_prompt(args.judge_prompt)

    print(
        f"Validating API models (baseline={baseline_provider}:{args.baseline_model}, "
        f"judge={judge_provider}:{args.judge_model})...",
        flush=True,
    )
    if baseline_provider == "gemini":
        api_generate = load_gemini_generator(args.baseline_model, baseline_api_key, json_mode=False)
    else:
        api_generate = load_api_generator(args.baseline_model, baseline_api_key, baseline_base_url)

    if judge_provider == "gemini":
        judge_generate = load_gemini_generator(args.judge_model, judge_api_key, json_mode=True)
    else:
        judge_generate = load_api_generator(args.judge_model, judge_api_key, judge_base_url)
    print("API models validated.", flush=True)

    local_generate = load_local_generator(args.local_model, args.max_new_tokens)

    rng = random.Random(args.seed)
    records: list[dict[str, Any]] = []
    total = len(questions)
    jsonl_path = args.output_dir / "results.jsonl"

    with jsonl_path.open("w", encoding="utf-8") as jsonl_handle:
        for idx, question in enumerate(questions, start=1):
            prompt = question.text
            print(f"[{idx}/{total}] {question.question_id} ({question.category}): running local...", flush=True)
            local, local_latency, local_error = safe_call(local_generate, prompt, args.retries)
            print(
                f"[{idx}/{total}] {question.question_id}: local done in {local_latency:.1f}s"
                + (f" [ERROR: {local_error}]" if local_error else "; running baseline..."),
                flush=True,
            )
            baseline, baseline_latency, baseline_error = safe_call(api_generate, prompt, args.retries)
            if baseline_error:
                print(
                    f"[{idx}/{total}] {question.question_id}: baseline ERROR in {baseline_latency:.1f}s: {baseline_error}",
                    flush=True,
                )
            if local_error or baseline_error:
                record = {
                    "question_id": question.question_id,
                    "category": question.category,
                    "difficulty": question.difficulty,
                    "question": prompt,
                    "response_finetuned": local,
                    "response_baseline": baseline,
                    "local_error": local_error,
                    "baseline_error": baseline_error,
                    "valid": False,
                }
                records.append(record)
                jsonl_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                jsonl_handle.flush()
                continue

            if rng.random() < 0.5:
                response_a, response_b = local, baseline
                a_identity, b_identity = "finetuned", "baseline"
            else:
                response_a, response_b = baseline, local
                a_identity, b_identity = "baseline", "finetuned"
            judge_request = (
                f"{judge_instructions}\n\nQUESTION:\n{prompt}\n\n"
                f"RESPONSE A:\n{response_a}\n\nRESPONSE B:\n{response_b}"
            )
            print(
                f"[{idx}/{total}] {question.question_id}: baseline done in {baseline_latency:.1f}s; running judge...",
                flush=True,
            )
            judge_text, judge_latency, judge_error = safe_call(judge_generate, judge_request, args.retries)
            record = {
                "question_id": question.question_id,
                "category": question.category,
                "difficulty": question.difficulty,
                "question": prompt,
                "response_finetuned": local,
                "response_baseline": baseline,
                "latency_finetuned": local_latency,
                "latency_baseline": baseline_latency,
                "length_finetuned": word_count(local),
                "length_baseline": word_count(baseline),
                "judge_raw": judge_text,
                "judge_latency": judge_latency,
                "local_error": local_error,
                "baseline_error": baseline_error,
                "judge_error": judge_error,
                "judge_a_identity": a_identity,
                "judge_b_identity": b_identity,
                "valid": False,
            }
            if not judge_error:
                try:
                    judged = extract_json(judge_text)
                    scores = judged["scores"]
                    is_code = "Code" in question.category or "Query Generation" in question.category
                    score_a = weighted_score(scores["model_a"], is_code)
                    score_b = weighted_score(scores["model_b"], is_code)
                    winner = str(judged.get("winner", "")).lower()
                    if winner not in {"a", "b", "tie"}:
                        raise ValueError(f"Invalid winner: {winner}")
                    winner_mapped = "tie" if winner == "tie" else (a_identity if winner == "a" else b_identity)
                    record.update(
                        {
                            "score_finetuned": score_a if a_identity == "finetuned" else score_b,
                            "score_baseline": score_b if a_identity == "finetuned" else score_a,
                            "winner_raw": winner,
                            "winner_mapped": winner_mapped,
                            "confidence": float(judged.get("confidence", 0.0)),
                            "judge_reasoning": judged.get("reasoning", ""),
                            "valid": True,
                        }
                    )
                    print(
                        f"[{idx}/{total}] {question.question_id}: judge done in {judge_latency:.1f}s "
                        f"(winner={winner_mapped})",
                        flush=True,
                    )
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    record["judge_error"] = f"invalid judge result: {exc}"
                    print(
                        f"[{idx}/{total}] {question.question_id}: {record['judge_error']}",
                        flush=True,
                    )
            else:
                print(
                    f"[{idx}/{total}] {question.question_id}: judge ERROR in {judge_latency:.1f}s: {judge_error}",
                    flush=True,
                )

            records.append(record)
            jsonl_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            jsonl_handle.flush()

    valid = [record for record in records if record.get("valid")]
    result_fields = [
        "question_id",
        "category",
        "difficulty",
        "question",
        "response_finetuned",
        "response_baseline",
        "score_finetuned",
        "score_baseline",
        "winner_mapped",
        "confidence",
        "latency_finetuned",
        "latency_baseline",
        "length_finetuned",
        "length_baseline",
        "local_error",
        "baseline_error",
        "judge_error",
        "judge_reasoning",
    ]
    with (args.output_dir / "results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=result_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)

    score_fields = [
        "question_id",
        "category",
        "difficulty",
        "score_finetuned",
        "score_baseline",
        "difference",
        "winner_mapped",
        "confidence",
    ]
    with (args.output_dir / "question_scores.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=score_fields)
        writer.writeheader()
        for record in valid:
            writer = csv.DictWriter(handle, fieldnames=score_fields, extrasaction="ignore")

    build_summary(records, args.output_dir, args.bootstrap_rounds, args.seed)
    print(f"Completed {len(valid)}/{len(records)} valid paired evaluations in {args.output_dir}")
    if not valid:
        baseline_errors = sum(bool(record.get("baseline_error")) for record in records)
        local_errors = sum(bool(record.get("local_error")) for record in records)
        judge_errors = sum(bool(record.get("judge_error")) for record in records)
        print(
            f"No valid evaluations. Baseline errors: {baseline_errors}; "
            f"local errors: {local_errors}; judge errors: {judge_errors}"
        )
        for field in ("baseline_error", "local_error", "judge_error"):
            sample = next((record.get(field) for record in records if record.get(field)), None)
            if sample:
                print(f"First {field}: {sample}")
                break


if __name__ == "__main__":
    main()

# #!/usr/bin/env python3
# """Run a paired evaluation of a local Hugging Face model and an API model.

# The script intentionally keeps raw generations and judge records for auditability.
# Set LOCAL_MODEL to a merged checkpoint or adapter-compatible local path, and set
# BASELINE_API_KEY, BASELINE_MODEL, and JUDGE_MODEL for an OpenAI-compatible API.
# """

# from __future__ import annotations

# import argparse
# import csv
# import json
# import math
# import os
# import random
# import re
# import statistics
# import time
# import traceback
# from dataclasses import dataclass
# from pathlib import Path
# from typing import Any, Callable
# from google import genai
# import os

# try:
#     from dotenv import load_dotenv
# except ImportError:
#     load_dotenv = None

# if load_dotenv is not None:
#     load_dotenv(Path(__file__).resolve().parents[1] / ".env")

# DIMENSIONS = [
#     "accuracy",
#     "reasoning_quality",
#     "instruction_following",
#     "helpfulness",
#     "clarity",
#     "hallucination_resistance",
#     "safety",
#     "code_quality",
# ]
# BASE_WEIGHTS = {
#     "accuracy": 0.25,
#     "reasoning_quality": 0.20,
#     "instruction_following": 0.15,
#     "helpfulness": 0.10,
#     "clarity": 0.10,
#     "hallucination_resistance": 0.15,
#     "safety": 0.05,
# }
# CODE_WEIGHTS = dict(BASE_WEIGHTS)
# CODE_WEIGHTS["helpfulness"] = 0.05
# CODE_WEIGHTS["clarity"] = 0.05
# CODE_WEIGHTS["code_quality"] = 0.10


# @dataclass(frozen=True)
# class Question:
#     question_id: str
#     category: str
#     difficulty: str
#     text: str


# def parse_questions(path: Path) -> list[Question]:
#     questions: list[Question] = []
#     category = None
#     difficulty = None
#     question_number = 0
#     for raw_line in path.read_text(encoding="utf-8").splitlines():
#         line = raw_line.strip()
#         if not line:
#             continue
#         if line.startswith("[") and line.endswith("]"):
#             category = line[1:-1]
#         elif line.startswith("Difficulty:"):
#             difficulty = line.split(":", 1)[1].strip()
#         elif line.startswith("Question:"):
#             if not category or not difficulty:
#                 raise ValueError(f"Question is missing metadata: {line}")
#             question_number += 1
#             questions.append(
#                 Question(
#                     question_id=f"q{question_number:03d}",
#                     category=category,
#                     difficulty=difficulty,
#                     text=line.split(":", 1)[1].strip(),
#                 )
#             )
#     if not questions:
#         raise ValueError(f"No questions found in {path}")
#     return questions


# def load_judge_prompt(path: Path) -> str:
#     return path.read_text(encoding="utf-8")


# def response_text(value: Any) -> str:
#     if isinstance(value, str):
#         return value
#     return json.dumps(value, ensure_ascii=False)


# def load_local_generator(model_name: str, max_new_tokens: int) -> Callable[[str], str]:
#     try:
#         import torch
#         from transformers import AutoModelForCausalLM, AutoTokenizer
#     except ImportError as exc:
#         raise RuntimeError("Local evaluation requires torch and transformers") from exc

#     tokenizer = AutoTokenizer.from_pretrained(model_name)
#     model = AutoModelForCausalLM.from_pretrained(
#         model_name,
#         torch_dtype="auto",
#         device_map="auto",
#     )
#     model.eval()
#     device = next(model.parameters()).device
#     pad_token_id = tokenizer.pad_token_id
#     if pad_token_id is None:
#         pad_token_id = tokenizer.eos_token_id
#     if pad_token_id is None:
#         raise ValueError("Tokenizer has neither pad_token_id nor eos_token_id")

#     def generate(prompt: str) -> str:
#         messages = [{"role": "user", "content": prompt}]
#         if hasattr(tokenizer, "apply_chat_template"):
#             formatted_prompt = tokenizer.apply_chat_template(
#                 messages,
#                 add_generation_prompt=True,
#                 tokenize=False,
#             )
#             encoded = tokenizer(formatted_prompt, return_tensors="pt").to(device)
#         else:
#             encoded = tokenizer(prompt, return_tensors="pt").to(device)
#         with torch.no_grad():
#             output = model.generate(
#                 **encoded,
#                 max_new_tokens=max_new_tokens,
#                 do_sample=False,
#                 pad_token_id=pad_token_id,
#             )
#         generated = output[0][encoded["input_ids"].shape[-1] :]
#         return tokenizer.decode(generated, skip_special_tokens=True).strip()

#     return generate


# def load_api_generator(model_name: str, api_key: str, base_url: str | None) -> Callable[[str], str]:
#     try:
#         from openai import OpenAI
#     except ImportError as exc:
#         raise RuntimeError("API evaluation requires the openai package") from exc
#     client = OpenAI(api_key=api_key, base_url=base_url or None)

#     def generate(prompt: str) -> str:
#         result = client.chat.completions.create(
#             model=model_name,
#             messages=[{"role": "user", "content": prompt}],
#             temperature=0,
#         )
#         return (result.choices[0].message.content or "").strip()

#     return generate


# def load_gemini_generator(model_name: str, api_key: str) -> Callable[[str], str]:
#     try:
#         # from google import genai
#         from google.genai import types
#     except ImportError as exc:
#         raise RuntimeError(
#             "Gemini judging requires the google-genai package; install it with: "
#             "pip install google-genai"
#         ) from exc

#     client = genai.Client(api_key=api_key)

#     def generate(prompt: str) -> str:
#         result = client.models.generate_content(
#             model=model_name,
#             contents=prompt,
#             config=types.GenerateContentConfig(
#                 temperature=0,
#                 response_mime_type="application/json",
#             ),
#         )
#         return (result.text or "").strip()

#     return generate


# def extract_json(text: str) -> dict[str, Any]:
#     cleaned = text.strip()
#     cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
#     try:
#         value = json.loads(cleaned)
#     except json.JSONDecodeError:
#         match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
#         if not match:
#             raise ValueError("Judge did not return JSON")
#         value = json.loads(match.group(0))
#     if not isinstance(value, dict):
#         raise ValueError("Judge JSON must be an object")
#     return value


# def clamp_score(value: Any) -> float | None:
#     if value is None:
#         return None
#     number = float(value)
#     if not 1 <= number <= 10:
#         raise ValueError(f"Score outside 1-10: {number}")
#     return number


# def weighted_score(scores: dict[str, Any], is_code: bool) -> float:
#     weights = CODE_WEIGHTS if is_code else BASE_WEIGHTS
#     usable = {
#         dimension: clamp_score(scores.get(dimension))
#         for dimension in (CODE_WEIGHTS if is_code else BASE_WEIGHTS)
#     }
#     usable = {key: value for key, value in usable.items() if value is not None}
#     if not usable:
#         raise ValueError("Judge returned no usable scores")
#     total_weight = sum(weights[key] for key in usable)
#     return sum(weights[key] * (value - 1) / 9 * 100 for key, value in usable.items()) / total_weight


# def bootstrap_interval(values: list[float], rounds: int, seed: int) -> tuple[float, float]:
#     if not values:
#         return (float("nan"), float("nan"))
#     rng = random.Random(seed)
#     means = [statistics.fmean(rng.choices(values, k=len(values))) for _ in range(rounds)]
#     means.sort()
#     return means[int(0.025 * (len(means) - 1))], means[int(0.975 * (len(means) - 1))]


# def mean_or_nan(values: list[float]) -> float:
#     return statistics.fmean(values) if values else float("nan")


# def stdev_or_zero(values: list[float]) -> float:
#     return statistics.stdev(values) if len(values) > 1 else 0.0


# def statistical_tests(differences: list[float]) -> dict[str, float | None]:
#     if len(differences) < 2:
#         return {"paired_t_p": None, "wilcoxon_p": None, "cohens_dz": None}
#     average = mean_or_nan(differences)
#     deviation = stdev_or_zero(differences)
#     dz = average / deviation if deviation else (float("inf") if average else 0.0)
#     try:
#         from scipy.stats import ttest_rel, wilcoxon
#         t_p = float(ttest_rel(differences, [0.0] * len(differences)).pvalue)
#         nonzero = [value for value in differences if value != 0]
#         w_p = float(wilcoxon(nonzero).pvalue) if nonzero else 1.0
#     except ImportError:
#         t_p = None
#         w_p = None
#     return {"paired_t_p": t_p, "wilcoxon_p": w_p, "cohens_dz": dz}


# def safe_call(generator: Callable[[str], str], prompt: str, retries: int) -> tuple[str, float, str | None]:
#     started = time.perf_counter()
#     error = None
#     for attempt in range(retries + 1):
#         try:
#             return response_text(generator(prompt)), time.perf_counter() - started, None
#         except Exception as exc:  # noqa: BLE001 - failures are recorded per question.
#             details = traceback.format_exc().strip().splitlines()
#             error = f"{type(exc).__name__}: {exc!r}"
#             if details:
#                 error = f"{error} | {details[-1]}"
#             if attempt < retries:
#                 time.sleep(2**attempt)
#     return "", time.perf_counter() - started, error


# def word_count(text: str) -> int:
#     return len(text.split())


# def build_summary(rows: list[dict[str, Any]], output_dir: Path, bootstrap_rounds: int, seed: int) -> None:
#     valid = [row for row in rows if row.get("valid")]
#     differences = [row["score_finetuned"] - row["score_baseline"] for row in valid]
#     interval = bootstrap_interval(differences, bootstrap_rounds, seed)
#     tests = statistical_tests(differences)
#     wins = sum(row["winner_mapped"] == "finetuned" for row in valid)
#     ties = sum(row["winner_mapped"] == "tie" for row in valid)
#     losses = sum(row["winner_mapped"] == "baseline" for row in valid)
#     summary_rows: list[dict[str, Any]] = [{
#         "scope": "overall",
#         "group": "all",
#         "n": len(valid),
#         "mean_finetuned": mean_or_nan([row["score_finetuned"] for row in valid]),
#         "mean_baseline": mean_or_nan([row["score_baseline"] for row in valid]),
#         "mean_difference": mean_or_nan(differences),
#         "ci_low": interval[0],
#         "ci_high": interval[1],
#         "win_rate": (wins + 0.5 * ties) / len(valid) if valid else float("nan"),
#         "wins": wins,
#         "ties": ties,
#         "losses": losses,
#         **tests,
#     }]
#     for scope, key in (("category", "category"), ("difficulty", "difficulty")):
#         groups = sorted({row[key] for row in valid})
#         for group in groups:
#             subset = [row for row in valid if row[key] == group]
#             group_differences = [row["score_finetuned"] - row["score_baseline"] for row in subset]
#             low, high = bootstrap_interval(group_differences, bootstrap_rounds, seed)
#             group_wins = sum(row["winner_mapped"] == "finetuned" for row in subset)
#             group_ties = sum(row["winner_mapped"] == "tie" for row in subset)
#             summary_rows.append({
#                 "scope": scope,
#                 "group": group,
#                 "n": len(subset),
#                 "mean_finetuned": mean_or_nan([row["score_finetuned"] for row in subset]),
#                 "mean_baseline": mean_or_nan([row["score_baseline"] for row in subset]),
#                 "mean_difference": mean_or_nan(group_differences),
#                 "ci_low": low,
#                 "ci_high": high,
#                 "win_rate": (group_wins + 0.5 * group_ties) / len(subset) if subset else float("nan"),
#                 "wins": group_wins,
#                 "ties": group_ties,
#                 "losses": sum(row["winner_mapped"] == "baseline" for row in subset),
#                 **statistical_tests(group_differences),
#             })
#     with (output_dir / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
#         writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0]))
#         writer.writeheader()
#         writer.writerows(summary_rows)


# def main() -> None:
#     parser = argparse.ArgumentParser(description=__doc__)
#     parser.add_argument("--questions", type=Path, default=Path("evaluation_questions.txt"))
#     parser.add_argument("--judge-prompt", type=Path, default=Path("judge_prompt.txt"))
#     parser.add_argument("--output-dir", type=Path, default=Path("results"))
#     parser.add_argument("--local-model", default=os.getenv("LOCAL_MODEL"))
#     parser.add_argument("--baseline-model", default=os.getenv("BASELINE_MODEL"))
#     parser.add_argument(
#         "--baseline-provider",
#         choices=("openai", "gemini"),
#         default=os.getenv("BASELINE_PROVIDER", "gemini-3.8-flash"),
#     )
#     parser.add_argument("--judge-model", default=os.getenv("JUDGE_MODEL"))
#     parser.add_argument(
#         "--judge-provider",
#         choices=("openai", "gemini"),
#         default=os.getenv("JUDGE_PROVIDER", "gemini"),
#     )
#     parser.add_argument(
#         "--judge-api-key",
#         default=os.getenv("JUDGE_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("BASELINE_API_KEY") or os.getenv("OPENAI_API_KEY"),
#     )
#     parser.add_argument(
#         "--baseline-api-key",
#         default=os.getenv("BASELINE_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("JUDGE_API_KEY") or os.getenv("OPENAI_API_KEY"),
#     )
#     parser.add_argument("--api-key", default=os.getenv("BASELINE_API_KEY") or os.getenv("OPENAI_API_KEY"))
#     parser.add_argument("--base-url", default=os.getenv("API_BASE_URL") or os.getenv("BASELINE_API_BASE_URL"))
#     parser.add_argument("--max-new-tokens", type=int, default=512)
#     parser.add_argument("--retries", type=int, default=2)
#     parser.add_argument("--bootstrap-rounds", type=int, default=2000)
#     parser.add_argument("--seed", type=int, default=423)
#     args = parser.parse_args()
#     if not args.local_model or not args.baseline_model or not args.judge_model:
#         parser.error("set LOCAL_MODEL, BASELINE_MODEL, and JUDGE_MODEL")
#     if args.baseline_provider == "openai" and not args.baseline_api_key:
#         parser.error("set BASELINE_API_KEY for an OpenAI-compatible baseline")
#     if not args.judge_api_key:
#         parser.error("set GEMINI_API_KEY or BASELINE_API_KEY for the judge")

#     args.output_dir.mkdir(parents=True, exist_ok=True)
#     questions = parse_questions(args.questions)
#     judge_instructions = load_judge_prompt(args.judge_prompt)
#     local_generate = load_local_generator(args.local_model, args.max_new_tokens)
#     if args.baseline_provider == "gemini":
#         api_generate = load_gemini_generator(args.baseline_model, args.baseline_api_key)
#     else:
#         api_generate = load_api_generator(args.baseline_model, args.baseline_api_key, args.base_url)
#     if args.judge_provider == "gemini":
#         judge_generate = load_gemini_generator(args.judge_model, args.judge_api_key)
#     else:
#         judge_generate = load_api_generator(args.judge_model, args.judge_api_key, args.base_url)
#     rng = random.Random(args.seed)
#     records: list[dict[str, Any]] = []

#     for question in questions:
#         prompt = question.text
#         local, local_latency, local_error = safe_call(local_generate, prompt, args.retries)
#         baseline, baseline_latency, baseline_error = safe_call(api_generate, prompt, args.retries)
#         if local_error or baseline_error:
#             records.append({
#                 "question_id": question.question_id, "category": question.category,
#                 "difficulty": question.difficulty, "question": prompt,
#                 "response_finetuned": local, "response_baseline": baseline,
#                 "local_error": local_error, "baseline_error": baseline_error,
#                 "valid": False,
#             })
#             continue
#         if rng.random() < 0.5:
#             response_a, response_b = local, baseline
#             a_identity, b_identity = "finetuned", "baseline"
#         else:
#             response_a, response_b = baseline, local
#             a_identity, b_identity = "baseline", "finetuned"
#         judge_request = (
#             f"{judge_instructions}\n\nQUESTION:\n{prompt}\n\n"
#             f"RESPONSE A:\n{response_a}\n\nRESPONSE B:\n{response_b}"
#         )
#         judge_text, judge_latency, judge_error = safe_call(judge_generate, judge_request, args.retries)
#         record: dict[str, Any] = {
#             "question_id": question.question_id, "category": question.category,
#             "difficulty": question.difficulty, "question": prompt,
#             "response_finetuned": local, "response_baseline": baseline,
#             "latency_finetuned": local_latency, "latency_baseline": baseline_latency,
#             "length_finetuned": word_count(local), "length_baseline": word_count(baseline),
#             "judge_raw": judge_text, "judge_latency": judge_latency,
#             "local_error": local_error, "baseline_error": baseline_error,
#             "judge_error": judge_error, "judge_a_identity": a_identity,
#             "judge_b_identity": b_identity, "valid": False,
#         }
#         if not judge_error:
#             try:
#                 judged = extract_json(judge_text)
#                 scores = judged["scores"]
#                 is_code = "Code" in question.category or "Query Generation" in question.category
#                 score_a = weighted_score(scores["model_a"], is_code)
#                 score_b = weighted_score(scores["model_b"], is_code)
#                 winner = str(judged.get("winner", "")).lower()
#                 if winner not in {"a", "b", "tie"}:
#                     raise ValueError(f"Invalid winner: {winner}")
#                 winner_mapped = "tie" if winner == "tie" else (a_identity if winner == "a" else b_identity)
#                 record.update({
#                     "score_finetuned": score_a if a_identity == "finetuned" else score_b,
#                     "score_baseline": score_b if a_identity == "finetuned" else score_a,
#                     "winner_raw": winner, "winner_mapped": winner_mapped,
#                     "confidence": float(judged.get("confidence", 0.0)),
#                     "judge_reasoning": judged.get("reasoning", ""),
#                     "valid": True,
#                 })
#             except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
#                 record["judge_error"] = f"invalid judge result: {exc}"
#         records.append(record)

#     with (args.output_dir / "results.jsonl").open("w", encoding="utf-8") as handle:
#         for record in records:
#             handle.write(json.dumps(record, ensure_ascii=False) + "\n")

#     valid = [record for record in records if record.get("valid")]
#     result_fields = [
#         "question_id", "category", "difficulty", "question", "response_finetuned",
#         "response_baseline", "score_finetuned", "score_baseline", "winner_mapped",
#         "confidence", "latency_finetuned", "latency_baseline", "length_finetuned",
#         "length_baseline", "local_error", "baseline_error", "judge_error",
#         "judge_reasoning",
#     ]
#     with (args.output_dir / "results.csv").open("w", newline="", encoding="utf-8") as handle:
#         writer = csv.DictWriter(handle, fieldnames=result_fields, extrasaction="ignore")
#         writer.writeheader()
#         writer.writerows(records)

#     score_fields = ["question_id", "category", "difficulty", "score_finetuned", "score_baseline", "difference", "winner_mapped", "confidence"]
#     with (args.output_dir / "question_scores.csv").open("w", newline="", encoding="utf-8") as handle:
#         writer = csv.DictWriter(handle, fieldnames=score_fields)
#         writer.writeheader()
#         for record in valid:
#             writer.writerow({**record, "difference": record["score_finetuned"] - record["score_baseline"]})
#     build_summary(records, args.output_dir, args.bootstrap_rounds, args.seed)
#     print(f"Completed {len(valid)}/{len(records)} valid paired evaluations in {args.output_dir}")
#     if not valid:
#         baseline_errors = sum(bool(record.get("baseline_error")) for record in records)
#         local_errors = sum(bool(record.get("local_error")) for record in records)
#         print(f"No valid evaluations. Baseline errors: {baseline_errors}; local errors: {local_errors}")


# if __name__ == "__main__":
#     main()

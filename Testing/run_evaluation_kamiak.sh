#!/bin/bash
#SBATCH --partition=kamiak
#SBATCH --job-name=dbms-llm-eval
#SBATCH --output=%x_%j.out
#SBATCH --error=%x_%j.err
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --gres=gpu:tesla:1
#SBATCH --time=2-00:00:00
#SBATCH --mail-type=FAIL,END
##SBATCH --mail-user=your.name@wsu.edu

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

module purge
module load python3

# Keep model and package caches outside the small home directory when possible.
if command -v mkworkspace >/dev/null 2>&1; then
    SCRATCH_ROOT="${KAMIAK_SCRATCH:-$(mkworkspace 2>/dev/null || true)}"
else
    SCRATCH_ROOT="${KAMIAK_SCRATCH:-${HOME}/kamiak_scratch}"
fi
SCRATCH_ROOT="${SCRATCH_ROOT:-${HOME}/kamiak_scratch}"
export HF_HOME="${SCRATCH_ROOT}/huggingface"
export HF_DATASETS_CACHE="${HF_HOME}/datasets"
export TRANSFORMERS_CACHE="${HF_HOME}/transformers"
export TOKENIZERS_PARALLELISM=false
mkdir -p "${HF_HOME}" "${HF_DATASETS_CACHE}" "${TRANSFORMERS_CACHE}"

VENV_DIR="${VENV_DIR:-${HOME}/llm_eval_venv}"
if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
    python3 -m venv "${VENV_DIR}"
fi
source "${VENV_DIR}/bin/activate"

if [[ "${SKIP_INSTALL:-0}" != "1" ]]; then
    python -m pip install --upgrade pip
    python -m pip install torch transformers openai scipy google-genai accelerate
fi

: "${BASELINE_API_KEY:?Set BASELINE_API_KEY before submitting the job}"
: "${GEMINI_API_KEY:?Set GEMINI_API_KEY before submitting the job}"
: "${BASELINE_MODEL:?Set BASELINE_MODEL before submitting the job}"
: "${JUDGE_MODEL:?Set JUDGE_MODEL before submitting the job}"

export LOCAL_MODEL="${LOCAL_MODEL:-${SCRIPT_DIR}/gguf_model}"
export JUDGE_PROVIDER="${JUDGE_PROVIDER:-gemini}"
export API_BASE_URL="${API_BASE_URL:-}"
OUTPUT_DIR="${OUTPUT_DIR:-${SCRIPT_DIR}/results_${SLURM_JOB_ID:-local}}"

python - <<'PY'
import os
import sys
import torch

print(f"Python: {sys.executable}")
print(f"PyTorch: {torch.__version__}")
print(f"CUDA available: {torch.cuda.is_available()}")
if not torch.cuda.is_available():
    raise SystemExit("CUDA is unavailable. Check the GPU request and loaded modules.")
print(f"GPU: {torch.cuda.get_device_name(0)}")
print(f"Local model: {os.environ['LOCAL_MODEL']}")
print(f"Judge provider: {os.environ['JUDGE_PROVIDER']}")
PY

srun --ntasks=1 python evaluation_pipeline.py \
    --questions evaluation_questions.txt \
    --judge-prompt judge_prompt.txt \
    --local-model "${LOCAL_MODEL}" \
    --baseline-model "${BASELINE_MODEL}" \
    --judge-model "${JUDGE_MODEL}" \
    --judge-provider "${JUDGE_PROVIDER}" \
    --output-dir "${OUTPUT_DIR}" \
    --bootstrap-rounds "${BOOTSTRAP_ROUNDS:-10000}" \
    --max-new-tokens "${MAX_NEW_TOKENS:-512}" \
    --retries "${RETRIES:-2}"

echo "Evaluation completed: $(date)"
echo "Results: ${OUTPUT_DIR}"

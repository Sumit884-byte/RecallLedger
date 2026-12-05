"""Kaggle notebook: Memory Trap at the agent level, open models, Recall Ledger vs flat memory.

Attach the `recall-ledger-src` dataset, turn on a GPU (T4 x2 is enough) and internet, and run all.
Outputs land in /kaggle/working/agent_runs/<model>/ and /kaggle/working/AGENT_MEMTRAP.md.

Each model runs in its own process so GPU memory is released between models.
"""

import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

MODELS = os.environ.get("MODELS", "Qwen/Qwen2.5-7B-Instruct,microsoft/Phi-4-mini-instruct").split(",")
SAMPLES = os.environ.get("SAMPLES", "2")
WORK = Path("/kaggle/working")
SRC = WORK / "recall-ledger"


def sh(*cmd, check=True):
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=check).returncode


# 1. code and data from the attached dataset
found = glob.glob("/kaggle/input/**/agent_memtrap.py", recursive=True)
if not found:
    sys.exit("attach the recall-ledger-src dataset")
root = Path(found[0]).parents[1]
shutil.copytree(root, SRC, dirs_exist_ok=True)
os.chdir(SRC)

# 2. dependencies; vLLM is optional, the script falls back to transformers without it
sh(sys.executable, "-m", "pip", "install", "-q", "relate-db==1.5.0", "sentence-transformers")
try:
    import vllm  # noqa: F401
except ImportError:
    sh(sys.executable, "-m", "pip", "install", "-q", "vllm", check=False)
sh("nvidia-smi", check=False)

# 3. one run per model, then the report
runs = []
for model in MODELS:
    out = WORK / "agent_runs" / model.split("/")[-1].lower()
    runs.append(str(out))
    code = sh(sys.executable, "eval/agent_memtrap.py", "run", "--model", model, "--out", str(out),
              "--samples", SAMPLES, check=False)
    if code:
        print(f"[warn] {model} exited with {code}; continuing", flush=True)

sh(sys.executable, "eval/agent_memtrap.py", "report", *runs, check=False)
for name in ("AGENT_MEMTRAP.md", "agent_memtrap_results.json"):
    if (SRC / "eval" / name).exists():
        shutil.copy(SRC / "eval" / name, WORK / name)
shutil.rmtree(SRC, ignore_errors=True)

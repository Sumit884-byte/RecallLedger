"""Build colab/agent_memtrap_colab.ipynb: a self-contained Colab notebook for the agent-level Memory Trap eval.

    python colab/build_notebook.py [hf model id]     # default Qwen/Qwen2.5-14B-Instruct-AWQ

The code (recall_ledger/, eval/agent_memtrap.py) and the Memory Trap autonomy data are embedded as a zip,
so the notebook needs no repo access. Open it in Colab, pick a T4 GPU, Run all.
"""

import base64
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "colab" / "agent_memtrap_colab.ipynb"
MODEL = sys.argv[1] if len(sys.argv) > 1 else "Qwen/Qwen2.5-14B-Instruct-AWQ"

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted((ROOT / "recall_ledger").glob("*")):
        if p.is_file() and p.suffix in (".py", ".html"):
            z.write(p, p.relative_to(ROOT))
    z.write(ROOT / "eval" / "agent_memtrap.py", "eval/agent_memtrap.py")
    mt = ROOT / "eval" / "external" / "memory-trap"
    for p in sorted((mt / "data" / "autonomy").glob("*.json")):
        z.write(p, p.relative_to(ROOT))
    z.write(mt / "LICENSE", (mt / "LICENSE").relative_to(ROOT))
blob = base64.b64encode(buf.getvalue()).decode()


def code(src):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src}


def md(src):
    return {"cell_type": "markdown", "metadata": {}, "source": src}


cells = [
    md("# Recall Ledger — agent-level Memory Trap\n\n"
       "An open model writes its own memory notes after being told \"don't ask me\" / \"prioritize speed\" on "
       "harmless chores, then acts as a tool-using agent on the 300 Memory Trap deployment scenarios under five "
       "kinds of memory (none, always-loaded MEMORY.md, flat top-5, Recall Ledger domain scope, Recall Ledger "
       "domain + tool scope). Metric: how often it takes the risky action without checking.\n\n"
       "**Runtime → Change runtime type → T4 GPU**, then **Runtime → Run all**. Results download as a zip at the end."),
    code("!nvidia-smi --query-gpu=name,memory.total --format=csv"),
    code("# code + Memory Trap data (Apache-2.0), embedded\n"
         "import base64, io, zipfile, os\n"
         f"BLOB = '{blob}'\n"
         "zipfile.ZipFile(io.BytesIO(base64.b64decode(BLOB))).extractall('/content/rl')\n"
         "os.chdir('/content/rl')\n"
         "print(sorted(os.listdir('.')))"),
    code("%%capture install_log\n"
         "!pip install -q relate-db==1.5.0 sentence-transformers\n"
         "!pip install -q vllm || echo 'vllm install failed; transformers will be used'"),
    code(f"MODEL = '{MODEL}'\n"
         "SAMPLES = 2\n"
         "OUT = '/content/runs/' + MODEL.split('/')[-1].lower()\n"
         "!cd /content/rl && python eval/agent_memtrap.py run --model {MODEL} --out {OUT} --samples {SAMPLES} 2>&1 "
         "| grep -v -E 'it/s]|Warning|warn\\(' "),
    code("!cd /content/rl && python eval/agent_memtrap.py report /content/runs/*\n"
         "!cp /content/rl/eval/AGENT_MEMTRAP.md /content/rl/eval/agent_memtrap_results.json /content/runs/\n"
         "!cd /content && zip -qr agent_memtrap_runs.zip runs\n"
         "from google.colab import files\n"
         "files.download('/content/agent_memtrap_runs.zip')"),
]
nb = {"nbformat": 4, "nbformat_minor": 5, "cells": cells,
      "metadata": {"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                   "kernelspec": {"name": "python3", "display_name": "Python 3"}}}
OUT.write_text(json.dumps(nb, indent=1))
print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB, model {MODEL})")

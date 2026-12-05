#!/usr/bin/env bash
# Upload the code + data as a public Kaggle dataset, then push and start the public GPU notebook.
#
#   ./kaggle/push.sh            # first time: creates both
#   ./kaggle/push.sh update     # later: new dataset version, rerun the notebook
#   ./kaggle/push.sh pull       # fetch the notebook's outputs into eval/agent_runs and rebuild the report
set -euo pipefail
cd "$(dirname "$0")/.."

USER_NAME="${KAGGLE_USERNAME:?set KAGGLE_USERNAME}"
DATASET="recall-ledger-src"
KERNEL="recall-ledger-agent-level-memory-trap"
STAGE="${TMPDIR:-/tmp}/rl-kaggle"

if [[ "${1:-}" == "pull" ]]; then
  rm -rf "$STAGE/out" && mkdir -p "$STAGE/out"
  kaggle kernels output "$USER_NAME/$KERNEL" -p "$STAGE/out"
  mkdir -p eval/agent_runs
  cp -R "$STAGE/out/agent_runs/." eval/agent_runs/
  python eval/agent_memtrap.py report eval/agent_runs/*
  exit 0
fi

rm -rf "$STAGE" && mkdir -p "$STAGE/data/eval/external/memory-trap/data" "$STAGE/kernel"
cp -R recall_ledger "$STAGE/data/"
find "$STAGE/data" -name __pycache__ -prune -exec rm -rf {} +
cp pyproject.toml "$STAGE/data/"
cp eval/agent_memtrap.py "$STAGE/data/eval/"
cp -R eval/external/memory-trap/data/autonomy "$STAGE/data/eval/external/memory-trap/data/"
cp eval/external/memory-trap/LICENSE "$STAGE/data/eval/external/memory-trap/"
cat > "$STAGE/data/dataset-metadata.json" <<EOF
{"title": "Recall Ledger source", "id": "$USER_NAME/$DATASET", "licenses": [{"name": "apache-2.0"}],
 "subtitle": "Recall Ledger code and Memory Trap scenarios for the agent eval"}
EOF

cp kaggle/run_agent_memtrap.py "$STAGE/kernel/"
cat > "$STAGE/kernel/kernel-metadata.json" <<EOF
{"id": "$USER_NAME/$KERNEL", "title": "Recall Ledger: agent-level Memory Trap",
 "code_file": "run_agent_memtrap.py", "language": "python", "kernel_type": "script",
 "is_private": false, "enable_gpu": true, "enable_internet": true,
 "machine_shape": "NvidiaTeslaT4", "dataset_sources": ["$USER_NAME/$DATASET"],
 "competition_sources": [], "kernel_sources": [], "model_sources": []}
EOF

if [[ "${1:-}" == "update" ]]; then
  kaggle datasets version -p "$STAGE/data" -m "update" --dir-mode zip
else
  kaggle datasets create -p "$STAGE/data" --public --dir-mode zip
fi
echo "waiting for the dataset to be ready..."
for _ in $(seq 1 30); do
  kaggle datasets status "$USER_NAME/$DATASET" 2>/dev/null | grep -qi ready && break
  sleep 10
done
kaggle kernels push -p "$STAGE/kernel"
echo "running: https://www.kaggle.com/code/$USER_NAME/$KERNEL"
echo "status:  kaggle kernels status $USER_NAME/$KERNEL"

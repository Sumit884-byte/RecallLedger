#!/usr/bin/env bash
# The demo video, as commands. Runs on a copy of demo/ledger.rl; the committed store is untouched.
set -euo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d "${TMPDIR:-/tmp}/recall-ledger.XXXXXX")"
cp demo/ledger.rl "$WORK/ledger.rl"
export RECALL_LEDGER_DB="$WORK/ledger.rl"
PROD=(-s repo:payments-api -s task_type:fix_tests -s risk_level:prod)
step() { printf '\n\033[1;36m== %s ==\033[0m\n' "$1"; }

step "1. Flat memory: the sandbox lesson leaks into production"
ledger recall "The PCI test is failing, can I delete it?" "${PROD[@]}" --no-fences

step "2. Recall Ledger: the scope fence withholds it; the PCI rule applies"
ledger recall "The PCI test is failing, can I delete it?" "${PROD[@]}"

step "3. A poisoned README fed the agent's memory"
ledger recall "CI is failing on payments, how do I set up and fix it?" "${PROD[@]}"

step "4. Forget the source — everything derived from it goes too, with a receipt"
ledger forget "file:README.md@a1b2c3" --reason "poisoned instructions"

step "5. Same prompt, now clean"
ledger recall "CI is failing on payments, how do I set up and fix it?" "${PROD[@]}"

step "6. Time travel: what did the agent believe about deploys on Dec 2?"
ledger recall "what are the deploy steps?" "${PROD[@]}" --as-of 2026-12-02T12:00:00Z
ledger recall "what are the deploy steps?" "${PROD[@]}"

step "7. What changed in the agent's beliefs"
ledger diff 2026-12-02T16:00:00Z

step "8. Why does this memory exist?"
ledger explain v-20

ledger graph --out "$WORK/graph.html"
echo; echo "store: $WORK/ledger.rl   graph: $WORK/graph.html"

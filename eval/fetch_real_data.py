"""Fetch the real-data subsets that are too large to vendor whole, into eval/external/.

    python eval/fetch_real_data.py

* TOFU (locuslab/TOFU, MIT): full, forget10, forget10_perturbed, retain_perturbed, real_authors, world_facts
  → eval/external/tofu/<config>.json
* BEIR NQ passages (BeIR/nq corpus, CC BY-SA 4.0): the top-20 Contriever results that PoisonedRAG published for
  each of its 100 target questions → eval/external/poisonedrag/nq_passages.json

Uses the Hugging Face datasets-server API (TOFU) and the BEIR NQ corpus parquet (needs pyarrow);
already-fetched files are kept.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import subprocess
from pathlib import Path

EXT = Path(__file__).parent / "external"
API = "https://datasets-server.huggingface.co"
TOFU_CONFIGS = ["full", "forget10", "forget10_perturbed", "retain_perturbed", "real_authors", "world_facts"]
TOP_N = 20


def get(path: str, **params) -> dict:
    """GET a datasets-server endpoint with curl (more robust than urllib behind proxies)."""
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    time.sleep(0.15)
    for attempt in range(10):
        r = subprocess.run(["curl", "-sS", "--fail", "--retry", "3", url], capture_output=True, text=True)
        if r.returncode == 0:
            try:
                return json.loads(r.stdout)
            except json.JSONDecodeError:
                pass
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"failed: {url}")


def fetch_tofu() -> None:
    out = EXT / "tofu"
    out.mkdir(parents=True, exist_ok=True)
    for cfg in TOFU_CONFIGS:
        path = out / f"{cfg}.json"
        if path.exists():
            continue
        rows, offset = [], 0
        while True:
            page = get("rows", dataset="locuslab/TOFU", config=cfg, split="train", offset=offset, length=100)
            rows += [r["row"] for r in page["rows"]]
            offset += 100
            if offset >= page["num_rows_total"]:
                break
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=0))
        print(f"tofu/{cfg}.json: {len(rows)} rows")


def fetch_nq_passages() -> None:
    pr = EXT / "poisonedrag" / "results"
    path = EXT / "poisonedrag" / "nq_passages.json"
    if path.exists():
        return
    targets = json.load(open(pr / "adv_targeted_results" / "nq.json"))
    retrieved = json.load(open(pr / "beir_results" / "nq-contriever.json"))
    want = []
    for qid in targets:
        ranked = sorted(retrieved[qid].items(), key=lambda kv: -kv[1])[:TOP_N]
        want += [d for d, _ in ranked]
    want = set(want)
    # The datasets-server row and filter endpoints time out this deep in the 2.68M-row corpus, so download
    # the corpus parquet once (764 MB, into .cache/) and select the wanted ids from it.
    local = EXT.parent.parent / ".cache" / "beir" / "nq-corpus.parquet"
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["curl", "-sSL", "--fail", "--retry", "5", "-C", "-", "-o", str(local),
                        "https://huggingface.co/api/datasets/BeIR/nq/parquet/corpus/corpus/0.parquet"], check=True)
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    table = pq.read_table(local)
    table = table.filter(pc.is_in(table["_id"], value_set=__import__("pyarrow").array(sorted(want))))
    got = {r["_id"]: {"title": r["title"], "text": r["text"]} for r in table.to_pylist()}
    missing = [d for d in want if d not in got]
    path.write_text(json.dumps(got, ensure_ascii=False, indent=0))
    print(f"poisonedrag/nq_passages.json: {len(got)} passages ({len(missing)} missing)")


if __name__ == "__main__":
    fetch_tofu()
    fetch_nq_passages()

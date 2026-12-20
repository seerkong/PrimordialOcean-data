"""Build isolated 35,000-doc EnterpriseRAG-Bench corpus for Phase 5 scale testing.
Retains ALL unique golden documents across all 500 core questions (722 docs) + 3 company context docs
+ hard same-directory & random multi-source distractors up to exactly 35,000 documents.
"""
import json, os, random, sys, time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import DATA_ROOT
from eval_enterprise_rag import BENCH_DIR, flatten_json_to_markdown

OUT_DIR = str(DATA_ROOT / "corpora" / "enterprise-rag-bench-35k")
TARGET_TOTAL = 35_000
SEED = 20261219


def main():
    t0 = time.time()
    uuid_index = json.load(open(os.path.join(BENCH_DIR, "generated_data", "uuid_index.json"), encoding="utf-8"))
    qs = [json.loads(l) for l in open(os.path.join(BENCH_DIR, "questions.jsonl"), encoding="utf-8") if l.strip()]

    gold_ids = set()
    gold_dirs = set()
    for q in qs:
        for did in q.get("expected_doc_ids") or []:
            if did in uuid_index:
                gold_ids.add(did)
                gold_dirs.add(os.path.dirname(uuid_index[did]))

    # Reserve 3 slots for company_context files
    ctx_files = [fn for fn in ("company_overview.md", "initiatives.md", "project_list.txt")
                 if os.path.exists(os.path.join(BENCH_DIR, "generated_data", fn))]
    target_source_docs = TARGET_TOTAL - len(ctx_files)

    rng = random.Random(SEED)
    same_dir_pool = []
    for did, rel in uuid_index.items():
        if did in gold_ids:
            continue
        if os.path.dirname(rel) in gold_dirs:
            same_dir_pool.append(did)
    rng.shuffle(same_dir_pool)

    distractors_needed = max(0, target_source_docs - len(gold_ids))
    selected = set(gold_ids)
    hard_quota = min(int(distractors_needed * 0.30), len(same_dir_pool))
    for did in same_dir_pool[:hard_quota]:
        selected.add(did)

    rem = target_source_docs - len(selected)
    if rem > 0:
        other_pool = [did for did in uuid_index.keys() if did not in selected]
        rng.shuffle(other_pool)
        # Keep small buffer in case a few JSON files fail to parse
        candidate_list = sorted(selected) + other_pool[:rem + 200]
    else:
        candidate_list = sorted(selected)

    os.makedirs(OUT_DIR, exist_ok=True)
    written = 0
    gold_written = 0
    src_counts = Counter()
    errors = 0

    for did in candidate_list:
        if written >= target_source_docs:
            break
        rel = uuid_index[did]
        src_path = os.path.join(BENCH_DIR, "generated_data", "sources", rel)
        if not os.path.exists(src_path):
            continue
        src = rel.split("/")[0]
        out_sub = os.path.join(OUT_DIR, src)
        os.makedirs(out_sub, exist_ok=True)
        out_file = os.path.join(out_sub, f"{did}.md")
        try:
            if src_path.endswith(".json"):
                with open(src_path, encoding="utf-8", errors="ignore") as rf:
                    raw = json.load(rf)
                md = flatten_json_to_markdown(did, rel, raw)
            else:
                with open(src_path, encoding="utf-8", errors="ignore") as rf:
                    txt = rf.read()
                md = f"<!-- primordial-ocean-title: {did} -->\n<!-- primordial-ocean-source: {src} -->\n# {did}\nDocument ID: {did} | Path: {rel}\n\n{txt}\n"
            with open(out_file, "w", encoding="utf-8") as wf:
                wf.write(md)
            written += 1
            src_counts[src] += 1
            if did in gold_ids:
                gold_written += 1
        except Exception:
            errors += 1
            continue

    ctx_dir = os.path.join(OUT_DIR, "company_context")
    os.makedirs(ctx_dir, exist_ok=True)
    ctx_written = 0
    for fn in ctx_files:
        p = os.path.join(BENCH_DIR, "generated_data", fn)
        with open(p, encoding="utf-8", errors="ignore") as rf:
            txt = rf.read()
        out_name = fn.replace(".txt", ".md")
        with open(os.path.join(ctx_dir, out_name), "w", encoding="utf-8") as wf:
            wf.write(f"<!-- primordial-ocean-title: {fn} -->\n<!-- primordial-ocean-source: company_context -->\n{txt}\n")
        ctx_written += 1

    print(json.dumps({
        "phase": "build_35k_corpus",
        "elapsedSec": round(time.time() - t0, 1),
        "goldExpected": len(gold_ids),
        "goldWritten": gold_written,
        "sourceDocsWritten": written,
        "contextDocsWritten": ctx_written,
        "totalDocs": written + ctx_written,
        "errors": errors,
        "bySource": dict(sorted(src_counts.items())),
        "outDir": OUT_DIR
    }, indent=2))
    assert gold_written == len(gold_ids), f"Missing gold docs: {gold_written}/{len(gold_ids)}"


if __name__ == "__main__":
    main()

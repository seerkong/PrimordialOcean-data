import json, os, re, sys, time, urllib.request, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import GOLD_DIR, REPORTS_DIR, benchmark_path

MODE = sys.argv[1]        # ORIGINAL / DIRECT / TWO_HOPS / THREE_HOPS
TAG = sys.argv[2]         # e.g. zero-change
MH_PORT = int(sys.argv[3])
DR_PORT = int(sys.argv[4])
ENDPOINT = sys.argv[5] if len(sys.argv) > 5 else "/search"
MH_PER_TYPE = int(sys.argv[6]) if len(sys.argv) > 6 else 40
DR_PER_TASK = int(sys.argv[7]) if len(sys.argv) > 7 else 30

MH_ROOT = benchmark_path("MultiHop-RAG", "MULTIHOP_RAG_DIR")
MH_ALL = json.load(open(os.path.join(MH_ROOT, "dataset", "MultiHopRAG.json"), encoding="utf-8"))
MH_MANIFEST = json.load(open(os.path.join(GOLD_DIR, "multihop-manifest.json"), encoding="utf-8"))
MH_BY_PATH = {d["path"]: d for d in MH_MANIFEST["docs"]}
DR_BASE = os.path.join(benchmark_path("DomainRAG", "DOMAINRAG_DIR"), "BCM", "labeled_data")
DR_MANIFEST = json.load(open(os.path.join(GOLD_DIR, "domainrag-manifest.json"), encoding="utf-8"))
DR_BY_PATH = {d["path"]: d for d in DR_MANIFEST["docs"]}
REPORTS = REPORTS_DIR

# Public stratified subset: first MH_PER_TYPE of each question_type in original file order
counts = {}
MH_QS = []
for row in MH_ALL:
    qt = row["question_type"]
    if counts.get(qt, 0) < MH_PER_TYPE:
        counts[qt] = counts.get(qt, 0) + 1
        MH_QS.append(row)

def post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))

def search(port, query, mode, limit=10, extra=None):
    q = query.strip()
    if len(q) > 500:
        q = q[:500]
    body = {"query": q, "mode": mode, "hitLimit": limit, "charBudget": 16000}
    if extra: body.update(extra)
    res = post(port, ENDPOINT, body)
    if isinstance(res, list):
        return res, {"hits": res}
    if "matches" in res:
        return res["matches"], res
    return res.get("hits", []), res

# 1. MultiHop-RAG retrieval
t0 = time.time()
mh_out = []
over200 = 0
for row in MH_QS:
    if len(row["query"]) > 200: over200 += 1
    hits, _ = search(MH_PORT, row["query"], MODE, limit=10)
    ret_list = []
    for h in hits:
        p = h.get("passage") or {}
        txt = p.get("text") or h.get("text") or h.get("excerpt") or ""
        ret_list.append({"text": txt, "path": p.get("path") or h.get("path")})
    mh_out.append({
        "query": row["query"],
        "answer": row["answer"],
        "question_type": row["question_type"],
        "retrieval_list": ret_list,
        "gold_list": row["evidence_list"]
    })
mh_file = os.path.join(REPORTS, f"multihop-retrieval-{TAG}-{MODE}.json")
json.dump(mh_out, open(mh_file, "w", encoding="utf-8"), ensure_ascii=False)
proc = subprocess.run(["python3", os.path.join(MH_ROOT, "retrieval_evaluate.py"), "--file", mh_file], capture_output=True, text=True)
dt_mh = time.time() - t0
print(f"=== MultiHop-RAG ({TAG} / {MODE}, n={len(MH_QS)} [{counts}], over200={over200}, {dt_mh:.1f}s) ===")
print(proc.stdout.strip())

doc_hit4 = doc_hit10 = doc_all10 = valid = 0
for item in mh_out:
    if item["question_type"] == "null_query": continue
    valid += 1
    gold_urls = {g["url"] for g in item["gold_list"] if g.get("url")}
    pred_urls = [MH_BY_PATH.get(r["path"], {}).get("url") for r in item["retrieval_list"]]
    if any(u in gold_urls for u in pred_urls[:4]): doc_hit4 += 1
    if any(u in gold_urls for u in pred_urls[:10]): doc_hit10 += 1
    if gold_urls and gold_urls.issubset(set(pred_urls[:10])): doc_all10 += 1
print(f"MultiHop-RAG doc-level: AnyHit@4={doc_hit4/valid:.4f} AnyHit@10={doc_hit10/valid:.4f} AllEvidenceDocs@10={doc_all10/valid:.4f}")

# 2. DomainRAG retrieval (5 tasks, first DR_PER_TASK per task)
def norm(s): return re.sub(r"\s+", "", str(s or "")).lower()

tasks = [
    ("multi-doc_qa", "multi-doc_qa/multidoc_qa.jsonl"),
    ("time-sensitive_qa", "time-sensitive_qa/time_sensitive.jsonl"),
    ("structured_qa", "structured_qa/structured_qa_twopositive.jsonl"),
    ("faithful_qa", "faithful_qa/faithful_qa.jsonl"),
    ("noisy_qa", "noisy_qa/noisy_qa_ver3.jsonl"),
]
dr_summary = {}
t1 = time.time()
for name, rel in tasks:
    rows = [json.loads(l) for l in open(os.path.join(DR_BASE, rel), encoding="utf-8") if l.strip()][:DR_PER_TASK]
    hit4 = hit10 = ans10 = all_docs10 = 0
    for row in rows:
        hits, _ = search(DR_PORT, row["question"], MODE, limit=10)
        pred_urls = [DR_BY_PATH.get((h.get("passage") or {}).get("path") or h.get("path"), {}).get("url", "") for h in hits]
        pred_texts = [norm((h.get("passage") or {}).get("text") or h.get("text") or h.get("excerpt") or "") for h in hits]
        gold_urls = set()
        for k in ("positive_reference", "positive_references"):
            v = row.get(k)
            if isinstance(v, dict) and v.get("url"): gold_urls.add(v["url"])
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, dict) and x.get("url"): gold_urls.add(x["url"])
        if row.get("url"): gold_urls.add(row["url"])
        if any(u in gold_urls for u in pred_urls[:4]): hit4 += 1
        if any(u in gold_urls for u in pred_urls[:10]): hit10 += 1
        if gold_urls and gold_urls.issubset(set(pred_urls[:10])): all_docs10 += 1
        ans_cands = []
        if "answers" in row:
            for a in row["answers"]:
                if isinstance(a, list): ans_cands.extend(a)
                else: ans_cands.append(a)
        elif "answer" in row:
            ans_cands.append(row["answer"][:20])
        joined = "".join(pred_texts[:10])
        if ans_cands and any(norm(a) and norm(a) in joined for a in ans_cands): ans10 += 1
    n = len(rows)
    dr_summary[name] = {"n": n, "docHit@4": round(hit4/n, 4), "docHit@10": round(hit10/n, 4), "allGoldDocs@10": round(all_docs10/n, 4), "ansInTop10": round(ans10/n, 4)}
dr_file = os.path.join(REPORTS, f"domainrag-retrieval-{TAG}-{MODE}.json")
json.dump(dr_summary, open(dr_file, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"=== DomainRAG ({TAG} / {MODE}, {DR_PER_TASK}/task, {time.time()-t1:.1f}s) ===")
print(json.dumps(dr_summary, ensure_ascii=False, indent=2))

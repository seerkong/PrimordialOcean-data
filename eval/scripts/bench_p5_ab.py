"""Zero-LLM controlled A/B retrieval benchmark for Phase 5.
Evaluates all 470 core EnterpriseRAG-Bench questions with golden docs (plus the 50q stratified subset & category breakdown)
against a running PrimordialOcean.Web MCP endpoint (`search`).
"""
import argparse, json, os, re, statistics, sys, time, urllib.request
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import benchmark_path

BENCH_DIR = benchmark_path("EnterpriseRAG-Bench", "ENTERPRISE_RAG_BENCH_DIR")
DSID_RX = re.compile(r"\bdsid_[0-9a-f]{32}\b")
QUOTAS = {
    "basic": 10, "semantic": 8, "intra_document_reasoning": 5, "project_related": 5,
    "constrained": 5, "conflicting_info": 5, "completeness": 4, "miscellaneous": 3,
    "high_level": 2, "info_not_found": 3,
}


def load_questions(limit=None):
    all_qs = [json.loads(l) for l in open(os.path.join(BENCH_DIR, "questions.jsonl"), encoding="utf-8") if l.strip()]
    strat_ids = set()
    counts = {}
    for q in all_qs:
        qt = q["question_type"]
        if counts.get(qt, 0) < QUOTAS.get(qt, 0):
            counts[qt] = counts.get(qt, 0) + 1
            strat_ids.add(q["question_id"])
    gold_qs = [q for q in all_qs if q.get("expected_doc_ids")]
    if limit:
        gold_qs = gold_qs[:limit]
    return gold_qs, strat_ids


def mcp_search(port, query, limit=8, mode="TWO_HOPS"):
    t0 = time.time()
    payload = {
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "search_knowledge", "arguments": {"query": query[:400], "mode": mode, "hitLimit": limit, "charBudget": 8000}}
    }
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/mcp",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    ms = (time.time() - t0) * 1000.0
    if "error" in data:
        raise RuntimeError(f"MCP error: {data['error']}")
    res = data.get("result", {})
    sc = res.get("structuredContent") or {}
    # Extract ordered unique doc IDs from structured matches if present, else fallback to text order
    ranked_docs = []
    seen = set()
    matches = sc.get("matches") or sc.get("results") or []
    for m in matches:
        p = str((m.get("passage") or {}).get("path") or m.get("path") or m.get("id") or "")
        for did in DSID_RX.findall(p):
            if did not in seen:
                seen.add(did)
                ranked_docs.append(did)
    if not ranked_docs:
        txt = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        for did in DSID_RX.findall(txt):
            if did not in seen:
                seen.add(did)
                ranked_docs.append(did)
    card_hits = sum(1 for m in matches if m.get("kind") == "CARD")
    return ranked_docs, ms, bool(sc.get("rerankApplied", False)), bool(sc.get("rerankBypassed", False)), card_hits


def percentile(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def summarize(rows):
    if not rows:
        return {}
    ms = [r["ms"] for r in rows]
    return {
        "n": len(rows),
        "recallAt8": round(statistics.mean(r["rec8"] for r in rows), 4),
        "recallAt5": round(statistics.mean(r["rec5"] for r in rows), 4),
        "hitAt1": round(statistics.mean(r["hit1"] for r in rows), 4),
        "hitAt8": round(statistics.mean(r["hit8"] for r in rows), 4),
        "mrrAt10": round(statistics.mean(r["mrr"] for r in rows), 4),
        "latencyMs": {
            "mean": round(statistics.mean(ms), 1),
            "p50": round(percentile(ms, 50), 1),
            "p95": round(percentile(ms, 95), 1),
            "max": round(max(ms), 1),
        },
        "rerankBypassRate": round(statistics.mean(1.0 if r.get("bypassed") else 0.0 for r in rows), 4),
        "rerankAppliedRate": round(statistics.mean(1.0 if r.get("rerankApplied") else 0.0 for r in rows), 4),
        "rerankedP50Ms": round(percentile([r["ms"] for r in rows if r.get("rerankApplied")], 50), 1),
        "bypassedP50Ms": round(percentile([r["ms"] for r in rows if r.get("bypassed")], 50), 1),
        "cardHitRate": round(statistics.mean(1.0 if r.get("cardHits", 0) > 0 else 0.0 for r in rows), 4),
        "avgCardsPerQuery": round(statistics.mean(r.get("cardHits", 0) for r in rows), 2),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--warmup", type=int, default=5)
    ap.add_argument("--search-limit", type=int, default=10)
    ap.add_argument("--mode", default="TWO_HOPS")
    args = ap.parse_args()

    qs, strat_ids = load_questions(args.limit if args.limit > 0 else None)
    for q in qs[:args.warmup]:
        mcp_search(args.port, q["question"], limit=args.search_limit, mode=args.mode)

    rows = []
    errors = 0
    t0 = time.time()
    for i, q in enumerate(qs):
        gold = set(q["expected_doc_ids"])
        try:
            ranked, ms, rr_applied, rr_bypassed, card_hits = mcp_search(args.port, q["question"], limit=args.search_limit, mode=args.mode)
        except Exception as e:
            errors += 1
            print(f"[ERR] {q['question_id']}: {e}", flush=True)
            continue
        top8 = ranked[:8]
        top5 = ranked[:5]
        rr = 0.0
        for rank, did in enumerate(ranked[:10], start=1):
            if did in gold:
                rr = 1.0 / rank
                break
        rows.append({
            "question_id": q["question_id"],
            "question_type": q["question_type"],
            "in_strat50": q["question_id"] in strat_ids,
            "gold_count": len(gold),
            "rec8": len(gold & set(top8)) / len(gold),
            "rec5": len(gold & set(top5)) / len(gold),
            "hit1": 1.0 if (ranked and ranked[0] in gold) else 0.0,
            "hit8": 1.0 if (gold & set(top8)) else 0.0,
            "mrr": rr,
            "ms": ms,
            "rerankApplied": rr_applied,
            "bypassed": rr_bypassed,
            "cardHits": card_hits,
            "top8": top8,
        })
        if (i + 1) % 50 == 0 or (i + 1) == len(qs):
            print(f"[{args.label}] {i+1}/{len(qs)} rec8={statistics.mean(r['rec8'] for r in rows):.4f} "
                  f"mrr={statistics.mean(r['mrr'] for r in rows):.4f} "
                  f"p50={percentile([r['ms'] for r in rows], 50):.1f}ms "
                  f"p95={percentile([r['ms'] for r in rows], 95):.1f}ms", flush=True)

    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["question_type"]].append(r)

    report = {
        "label": args.label,
        "elapsedSec": round(time.time() - t0, 1),
        "errors": errors,
        "overall": summarize(rows),
        "strat50": summarize([r for r in rows if r["in_strat50"]]),
        "byCategory": {k: summarize(v) for k, v in sorted(by_cat.items())},
        "samples": rows,
    }
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps({"label": args.label, "overall": report["overall"], "strat50": report["strat50"],
                      "semantic": report["byCategory"].get("semantic", {})}, indent=2))


if __name__ == "__main__":
    main()

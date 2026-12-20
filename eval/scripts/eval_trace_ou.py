import concurrent.futures, csv, json, os, re, sys, time, urllib.request
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import REPORTS_DIR, benchmark_path, load_llm_provider

SPLIT = sys.argv[1] if len(sys.argv) > 1 else "test"
DATA_CSV = os.path.join(benchmark_path("TRACE-OU-Bench", "TRACE_OU_BENCH_DIR"), "data", f"{SPLIT}.csv")
BASE_URL, API_KEY, MODEL_ID, MODEL_IDENTITY = load_llm_provider()
REPORTS = REPORTS_DIR

with open(DATA_CSV, encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

OVERBROAD_ROOT_TYPES = {"entity", "thing", "object", "item", "concept"}

def collect_revision_hints(row):
    """Mirrors PrimordialOcean ProposalVerifier.CollectRevisionHints (100% deterministic, domain-neutral)."""
    hints = []
    action = (row.get("action") or "").strip().upper()
    rel = (row.get("relation") or "").strip()
    subj = (row.get("subject_type") or "").strip()
    obj = (row.get("object_type") or "").strip()
    target_ctx = (row.get("target_relation_context_text") or "").strip()
    if action == "NO_UPDATE":
        return hints
    if rel:
        if "::" in rel or "->" in rel:
            hints.append(f"malformed_predicate_signature: relation '{rel}' embeds '::'/'->' and should be normalized to a clean predicate name")
        base_rel = rel.split("::")[0].strip()
        toks = [t for t in re.split(r"[_\s\-/]+", base_rel) if t]
        if len(toks) >= 4:
            hints.append(f"overly_narrow_predicate: '{base_rel}' has {len(toks)} tokens and may need generalization or attribute modeling")
    if subj.lower() in OVERBROAD_ROOT_TYPES:
        hints.append(f"overbroad_domain_type: subject_type='{subj}' is a generic root type that may need narrowing")
    if obj.lower() in OVERBROAD_ROOT_TYPES:
        hints.append(f"overbroad_range_type: object_type='{obj}' is a generic root type that may need narrowing")
    if action == "SPECIALIZE_RELATION" and target_ctx:
        hints.append("check_specialization_parent: verify whether proposed relation is a true subtype of target_context or should be converted to ADD_RELATION (MODIFY)")
    if action in ("GENERALIZE_DOMAIN", "GENERALIZE_RANGE") and target_ctx:
        hints.append("check_generalization_scope: verify whether widening domain/range preserves semantics or should be narrowed/adjusted (MODIFY)")
    return hints

def llm_adjudicate(row, hints):
    prompt = (
        "You are a calibrated 4-tier ontology update governance adjudicator (PrimordialOcean P2-2 protocol). "
        "Classify the candidate ontology update into ACCEPT, MODIFY, REJECT, or INSUFFICIENT_EVIDENCE using evidence + deterministic RevisionHints.\n"
        "Decision Policy:\n"
        "1. ACCEPT:\n"
        "   - For NO_UPDATE: default ACCEPT when the rationale plausibly shows the text is already covered or requires no schema change.\n"
        "   - For ADD_RELATION / SPECIALIZE_RELATION / GENERALIZE_*: ACCEPT ONLY when evidence aligns, the relation is genuinely new and non-duplicate, AND there are NO unresolved structural defects in RevisionHints (clean predicate name, specific non-overbroad domain/range types, and valid parent relation).\n"
        "2. MODIFY (PREFERRED over blind ACCEPT or harsh REJECT whenever a grounded schema update has a fixable structural defect!):\n"
        "   - Choose MODIFY when an ADD_RELATION / SPECIALIZE_RELATION / GENERALIZE_* candidate has grounded alignment (exact/token_exact, hard_validation_pass=1) and describes a real reusable semantic relation (not an exact duplicate or pure numeric KPI), AND any of these fixable issues holds:\n"
        "     (a) malformed_predicate_signature: relation name embeds '::' or '->' (must normalize predicate name -> MODIFY, NEVER ACCEPT);\n"
        "     (b) overbroad_domain_type / overbroad_range_type: uses generic 'Entity'/'Thing' when a narrower entity type fits the rationale -> MODIFY instead of ACCEPT;\n"
        "     (c) overly_narrow_predicate (>=4 tokens) that can be generalized to a cleaner reusable predicate -> MODIFY;\n"
        "     (d) SPECIALIZE_RELATION whose target_context parent is semantically mismatched or unrelated, yet the proposed relation itself is a valid new relation that should become ADD_RELATION -> MODIFY instead of REJECT.\n"
        "3. REJECT: Direct contradiction, unextractable quote, hard validation failure, exact/true synonym duplicate already in snapshot_inventory, pure accounting metric/numeric reporting fact, or invalid/unwarranted generalization.\n"
        "4. INSUFFICIENT_EVIDENCE: Evidence neither confirms nor refutes the candidate.\n"
        "Respond with ONLY JSON (put 'reason' first): {\"reason\":\"brief grounded analysis\",\"decision\":\"ACCEPT|MODIFY|REJECT|INSUFFICIENT_EVIDENCE\",\"suggestedModification\":\"only for MODIFY else null\"}"
    )
    hints_text = "; ".join(hints) if hints else "none"
    material = (
        f"action={row['action']} | relation={row['relation']} ({row['subject_type']} -> {row['object_type']})\n"
        f"evidence_alignment_status={row['evidence_alignment_status']} | char_span=[{row['evidence_source_char_start']}..{row['evidence_source_char_end_exclusive']}]\n"
        f"hard_validation_pass={row['hard_validation_pass']} | section_quality={row['section_quality_flag']}\n"
        f"revision_hints={hints_text}\n"
        f"exact_signature_existing={row['exact_signature_existing_relations_text'][:300]}\n"
        f"target_context={row['target_relation_context_text'][:300]}\n"
        f"snapshot_inventory_excerpt={row.get('snapshot_relation_inventory_text', '')[:600]}\n"
        f"rationale={row['rationale'][:500]}"
    )
    body = json.dumps({
        "model": MODEL_ID,
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": material}],
        "temperature": 0.0,
        "max_tokens": 1200
    }).encode("utf-8")
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                f"{BASE_URL}/chat/completions",
                data=body,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}", "User-Agent": "PrimordialOcean/1.0"}
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                txt = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"]
            i, j = txt.find("{"), txt.rfind("}")
            if i >= 0 and j > i:
                s = txt[i:j+1]
                try:
                    obj = json.loads(s)
                except json.JSONDecodeError:
                    s = re.sub(r"[\x00-\x1f]", " ", s)
                    obj = json.loads(s)
            else:
                m = re.search(r'"decision"\s*:\s*"(ACCEPT|MODIFY|REJECT|INSUFFICIENT_EVIDENCE)"', txt, re.I)
                obj = {"decision": m.group(1).upper(), "reason": "regex_recovered"} if m else {}
            d = str(obj.get("decision", "")).upper().strip()
            if d not in ("ACCEPT", "MODIFY", "REJECT", "INSUFFICIENT_EVIDENCE"):
                if attempt < 2:
                    time.sleep(1.0)
                    continue
                d = "REJECT"
            return d, str(obj.get("reason", ""))
        except Exception:
            if attempt == 2:
                return "REJECT", "fallback"
            time.sleep(1.0)

def deterministic_adjudicate(row):
    # Strict evidence sovereignty: non_extractable quote or hard validation failure ALWAYS deterministically REJECT
    if row["evidence_alignment_status"] == "non_extractable" or row["hard_validation_pass"] == "0":
        return "REJECT", "deterministic: evidence not verbatim in source or hard check failed"
    if row["action"] == "ADD_RELATION" and row["exact_signature_existing_relations_text"].strip():
        return "REJECT", "deterministic: exact relation signature already exists"
    return None, ""

t0 = time.time()
def evaluate_row(row):
    det, det_reason = deterministic_adjudicate(row)
    hints = collect_revision_hints(row)
    if det is not None:
        pred, source, reason = det, "DETERMINISTIC", det_reason
    else:
        pred, reason = llm_adjudicate(row, hints)
        source = "MODEL"
    gold = row["final_decision"].strip().upper()
    has_span = bool(row["evidence_source_char_start"] and row["evidence_source_char_end_exclusive"])
    return {"id": row["candidate_id"], "action": row["action"], "hints": hints, "gold": gold, "pred": pred, "source": source, "alignment": row["evidence_alignment_status"], "hasSpan": has_span, "reason": reason}

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
    results = list(ex.map(evaluate_row, rows))

labels = ["ACCEPT", "MODIFY", "REJECT", "INSUFFICIENT_EVIDENCE"]
gold_dist = Counter(r["gold"] for r in results)
pred_dist = Counter(r["pred"] for r in results)
per_class = {}
f1_present = []
f1_all4 = []
for lbl in labels:
    tp = sum(1 for r in results if r["gold"] == lbl and r["pred"] == lbl)
    fp = sum(1 for r in results if r["gold"] != lbl and r["pred"] == lbl)
    fn = sum(1 for r in results if r["gold"] == lbl and r["pred"] != lbl)
    p = tp / (tp + fp) if (tp + fp) else 0.0
    rc = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * rc / (p + rc) if (p + rc) else 0.0
    per_class[lbl] = {"gold": gold_dist[lbl], "pred": pred_dist[lbl], "tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(rc, 4), "f1": round(f1, 4)}
    f1_all4.append(f1)
    if gold_dist[lbl] > 0:
        f1_present.append(f1)

acc = sum(1 for r in results if r["gold"] == r["pred"]) / len(results)
span_rows = [r for r in results if r["hasSpan"]]
span_acc = sum(1 for r in span_rows if r["gold"] == r["pred"]) / len(span_rows) if span_rows else 0.0

report = {
    "benchmark": f"TRACE-OU-Bench ({SPLIT}.csv, local metadata/alignment without SEC network download)",
    "split": SPLIT,
    "total": len(results),
    "model": MODEL_IDENTITY,
    "elapsedSec": round(time.time() - t0, 1),
    "decidedBy": dict(Counter(r["source"] for r in results)),
    "goldClassDistribution": dict(gold_dist),
    "predClassDistribution": dict(pred_dist),
    "accuracy": round(acc, 4),
    "macroF1OverPresentClasses3": round(sum(f1_present) / len(f1_present), 4),
    "macroF1OverAll4Classes": round(sum(f1_all4) / len(f1_all4), 4),
    "withExactCharSpanAccuracy": {"n": len(span_rows), "accuracy": round(span_acc, 4)},
    "perClass": per_class
}
ts = time.strftime("%Y%m%dT%H%M%S")
out = os.path.join(REPORTS, f"trace-ou-p2-2-{SPLIT}-{ts}.json")
json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("SAVED:", out)
print(json.dumps(report, ensure_ascii=False, indent=2))

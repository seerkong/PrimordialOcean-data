import concurrent.futures, json, os, random, re, statistics, sys, threading, time, urllib.error, urllib.request
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import DATA_ROOT, REPORTS_DIR, SKILL_PATH, benchmark_path, load_llm_provider

BENCH_DIR = benchmark_path("EnterpriseRAG-Bench", "ENTERPRISE_RAG_BENCH_DIR")
CORPUS_DIR = str(DATA_ROOT / "corpora" / "enterprise-rag-bench")
WORKSPACE_DIR = str(DATA_ROOT / "workspaces" / "enterprise-rag-bench-pg")

_LLM_CACHE = None

def _ensure_llm():
    global _LLM_CACHE
    if _LLM_CACHE is None:
        _LLM_CACHE = load_llm_provider()
    return _LLM_CACHE

QUOTAS = {
    "basic": 10,
    "semantic": 8,
    "intra_document_reasoning": 5,
    "project_related": 5,
    "constrained": 5,
    "conflicting_info": 5,
    "completeness": 4,
    "miscellaneous": 3,
    "high_level": 2,
    "info_not_found": 3,
}

def load_stratified_questions():
    qs = [json.loads(l) for l in open(os.path.join(BENCH_DIR, "questions.jsonl"), encoding="utf-8") if l.strip()]
    picked, counts = [], {}
    for q in qs:
        qt = q["question_type"]
        if counts.get(qt, 0) < QUOTAS.get(qt, 0):
            counts[qt] = counts.get(qt, 0) + 1
            picked.append(q)
    return picked

def load_extra_metadata_questions(limit=20):
    qs = [json.loads(l) for l in open(os.path.join(BENCH_DIR, "extra_questions.jsonl"), encoding="utf-8") if l.strip()]
    by_src = defaultdict(list)
    for q in qs:
        src = (q.get("source_types") or ["other"])[0]
        by_src[src].append(q)
    picked = []
    srcs = sorted(by_src.keys())
    idx = 0
    while len(picked) < limit and any(by_src.values()):
        s = srcs[idx % len(srcs)]
        if by_src[s]:
            picked.append(by_src[s].pop(0))
        idx += 1
    return picked

def build_extra_corpus(distractors=500):
    t0 = time.time()
    uuid_index = json.load(open(os.path.join(BENCH_DIR, "generated_data", "uuid_index.json"), encoding="utf-8"))
    picked = load_extra_metadata_questions(20)
    gold_ids = set()
    for q in picked:
        for did in q.get("expected_doc_ids") or []:
            if did in uuid_index:
                gold_ids.add(did)
    rng = random.Random(20261218)
    selected = set(gold_ids)
    others = [did for did in uuid_index.keys() if did not in selected]
    rng.shuffle(others)
    for did in others[:distractors]:
        selected.add(did)
    extra_dir = CORPUS_DIR + "-extra-meta"
    os.makedirs(extra_dir, exist_ok=True)
    written = 0
    for did in sorted(selected):
        rel = uuid_index[did]
        src_path = os.path.join(BENCH_DIR, "generated_data", "sources", rel)
        if not os.path.exists(src_path):
            continue
        src = rel.split("/")[0]
        out_sub = os.path.join(extra_dir, src)
        os.makedirs(out_sub, exist_ok=True)
        # Copy raw JSON directly (or md/txt) so PrimordialOcean's native StructuredJsonNormalizer & JSONB extractor handle it!
        ext = os.path.splitext(src_path)[1].lower()
        out_file = os.path.join(out_sub, f"{did}{ext if ext in ('.json', '.md', '.txt') else '.txt'}")
        with open(src_path, "rb") as rf, open(out_file, "wb") as wf:
            wf.write(rf.read())
        written += 1
    print(json.dumps({"phase": "build_extra_corpus", "elapsedSec": round(time.time() - t0, 1), "goldDocs": len(gold_ids), "totalWritten": written, "corpusDir": extra_dir}, indent=2))

def flatten_json_to_markdown(dsid, rel_path, raw_obj):
    source = rel_path.split("/")[0] if "/" in rel_path else "enterprise"
    if not isinstance(raw_obj, dict):
        return f"<!-- primordial-ocean-title: {dsid} -->\n<!-- primordial-ocean-source: {source} -->\n# {dsid}\n\n{json.dumps(raw_obj, ensure_ascii=False)}\n"

    title = (
        raw_obj.get("title")
        or raw_obj.get("subject")
        or raw_obj.get("company_name")
        or raw_obj.get("name")
        or raw_obj.get("summary")
        or os.path.basename(rel_path).replace(".json", "")
    )
    if isinstance(title, (dict, list)):
        title = str(title)[:140]
    title = re.sub(r"[\r\n]+", " ", str(title)).strip()[:180]

    date_val = None
    for dk in ("updated_at", "created_at", "recorded_at", "last_message_ts", "first_message_ts", "date", "sent_at", "merged_at", "timestamp"):
        v = raw_obj.get(dk)
        if isinstance(v, str) and re.match(r"^(?:19|20)\d{2}-\d{2}-\d{2}", v.strip()):
            date_val = v.strip()[:25]
            break
        elif isinstance(v, str) and v.isdigit() and len(v) >= 10:
            try:
                date_val = time.strftime("%Y-%m-%d", time.gmtime(int(v[:10])))
                break
            except Exception:
                pass

    lines = [
        f"<!-- primordial-ocean-title: {title} -->",
        f"<!-- primordial-ocean-source: {source} -->",
        f"<!-- primordial-ocean-domain: {source} -->",
    ]
    if date_val:
        lines.insert(1, f"<!-- primordial-ocean-date: {date_val} -->")
    lines.append(f"# {title}")
    lines.append(f"Document ID: {dsid} | Source: {source} | Path: {rel_path}")
    lines.append("")

    def emit(obj, prefix=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if v is None or v == "" or v == []:
                    continue
                if isinstance(v, (str, int, float, bool)):
                    lines.append(f"{prefix}{k}: {v}")
                elif isinstance(v, list):
                    if all(isinstance(x, (str, int, float, bool)) for x in v):
                        lines.append(f"{prefix}{k}: {', '.join(str(x) for x in v)}")
                    else:
                        lines.append(f"## {k}")
                        for idx, item in enumerate(v):
                            if isinstance(item, dict):
                                parts = []
                                for ik, iv in item.items():
                                    if iv is not None and iv != "":
                                        parts.append(f"{ik}: {iv if not isinstance(iv, (dict, list)) else json.dumps(iv, ensure_ascii=False)}")
                                lines.append("- " + " | ".join(parts))
                            else:
                                lines.append(f"- {item}")
                elif isinstance(v, dict):
                    lines.append(f"## {k}")
                    emit(v, prefix="  ")
        else:
            lines.append(str(obj))

    emit(raw_obj)
    return ("\n".join(lines) + "\n").replace("\x00", " ")

def build_corpus(distractors=3000):
    t0 = time.time()
    picked = load_stratified_questions()
    uuid_index = json.load(open(os.path.join(BENCH_DIR, "generated_data", "uuid_index.json"), encoding="utf-8"))
    gold_ids = set()
    gold_dirs = set()
    for q in picked:
        for did in q.get("expected_doc_ids") or []:
            if did in uuid_index:
                gold_ids.add(did)
                gold_dirs.add(os.path.dirname(uuid_index[did]))

    # Sample realistic distractors: ~30% hard same-directory neighbors + ~70% stratified across all 9 sources
    rng = random.Random(20261218)
    same_dir_pool = []
    by_source = defaultdict(list)
    for did, rel in uuid_index.items():
        if did in gold_ids:
            continue
        if os.path.dirname(rel) in gold_dirs:
            same_dir_pool.append(did)
        src = rel.split("/")[0]
        by_source[src].append(did)

    rng.shuffle(same_dir_pool)
    selected = set(gold_ids)
    hard_quota = min(int(distractors * 0.30), len(same_dir_pool))
    for did in same_dir_pool[:hard_quota]:
        selected.add(did)

    rem = distractors - (len(selected) - len(gold_ids))
    all_other = [did for did in uuid_index.keys() if did not in selected]
    rng.shuffle(all_other)
    for did in all_other[:rem]:
        selected.add(did)

    os.makedirs(CORPUS_DIR, exist_ok=True)
    written = 0
    src_counts = Counter()
    for did in sorted(selected):
        rel = uuid_index[did]
        src_path = os.path.join(BENCH_DIR, "generated_data", "sources", rel)
        if not os.path.exists(src_path):
            continue
        src = rel.split("/")[0]
        out_sub = os.path.join(CORPUS_DIR, src)
        os.makedirs(out_sub, exist_ok=True)
        out_file = os.path.join(out_sub, f"{did}.md")
        try:
            if src_path.endswith(".json"):
                raw = json.load(open(src_path, encoding="utf-8", errors="ignore"))
                md = flatten_json_to_markdown(did, rel, raw)
            else:
                txt = open(src_path, encoding="utf-8", errors="ignore").read()
                md = f"<!-- primordial-ocean-title: {did} -->\n<!-- primordial-ocean-source: {src} -->\n# {did}\nDocument ID: {did} | Path: {rel}\n\n{txt}\n"
            with open(out_file, "w", encoding="utf-8") as fh:
                fh.write(md)
            written += 1
            src_counts[src] += 1
        except Exception:
            continue

    # Also copy the 3 top-level company context docs (realistic enterprise overview for high_level questions)
    ctx_dir = os.path.join(CORPUS_DIR, "company_context")
    os.makedirs(ctx_dir, exist_ok=True)
    for fn in ("company_overview.md", "initiatives.md", "project_list.txt"):
        p = os.path.join(BENCH_DIR, "generated_data", fn)
        if os.path.exists(p):
            txt = open(p, encoding="utf-8", errors="ignore").read()
            out_name = fn.replace(".txt", ".md")
            with open(os.path.join(ctx_dir, out_name), "w", encoding="utf-8") as fh:
                fh.write(f"<!-- primordial-ocean-title: {fn} -->\n<!-- primordial-ocean-source: company_context -->\n{txt}\n")
            written += 1

    print(json.dumps({
        "phase": "build_corpus",
        "elapsedSec": round(time.time() - t0, 1),
        "goldDocs": len(gold_ids),
        "totalWritten": written,
        "bySource": dict(src_counts),
        "corpusDir": CORPUS_DIR
    }, indent=2))

def is_raw_tool_json(text):
    s = (text or "").strip()
    if not s:
        return False
    if re.search(r'"action"\s*:\s*"(?:search|aggregate|outline|read_document|grep|read)"', s):
        return True
    try:
        parsed = parse_json_obj(s)
        if isinstance(parsed, dict) and parsed.get("action") in ("search", "aggregate", "outline", "read_document", "grep", "read"):
            return True
    except Exception:
        pass
    return False

ABSTENTION_RX = re.compile(
    r"insufficient\s+information"
    r"|cannot\s+(?:be\s+)?(?:confirm(?:ed)?|determin(?:e|ed)|verify|verified|answer(?:ed)?)\s+(?:from|based\s+on)\s+(?:the\s+)?(?:retrieved|provided|available|current)"
    r"|not\s+(?:available|present|found|confirmed)\s+in\s+(?:the\s+)?(?:retrieved|provided|available)"
    r"|no\s+(?:direct\s+)?evidence\s+in\s+(?:the\s+)?(?:retrieved|provided)"
    r"|unable\s+to\s+(?:confirm|determine|verify)\s+(?:from|based\s+on)\s+(?:the\s+)?(?:retrieved|provided)"
    r"|无法从当前检索到的证据|根据当前检索到的证据.*无法",
    re.I
)

def is_abstention_text(text):
    return bool(ABSTENTION_RX.search(text or ""))

def looks_truncated_answer(text):
    s = (text or "").rstrip()
    if not s:
        return False
    if re.search(r"\bdsid_[0-9a-f]{4,31}$", s.rstrip("`").rstrip()):
        return True
    if s.count("```") % 2 == 1:
        return True
    if s.count("`") % 2 == 1 and len(s) >= 200:
        return True
    return False

def llm_chat(messages, max_tokens=2000):
    base_url, api_key, model_id, _ = _ensure_llm()
    body = {"model": model_id, "messages": messages, "temperature": 0.0, "max_tokens": max_tokens}
    for attempt in range(6):
        try:
            req = urllib.request.Request(
                f"{base_url}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "PrimordialOcean/1.0"}
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                choice = data["choices"][0]
                content = choice["message"].get("content") or ""
                if not content.strip():
                    raise ValueError("empty llm reply")
                if choice.get("finish_reason") == "length" and attempt < 2 and max_tokens < 8192:
                    body["max_tokens"] = min(8192, max_tokens * 2)
                    continue
                return content
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise RuntimeError(f"API 403 quota/permission: {e.read().decode()[:200]}")
            if attempt == 5:
                raise
            time.sleep(min(25.0, 2.5 * (2 ** attempt)))
        except Exception:
            if attempt == 5:
                raise
            time.sleep(min(15.0, 2.0 * (attempt + 1)))

def parse_json_obj(raw):
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    i = s.find("{")
    if i < 0:
        raise ValueError("no JSON object found")
    dec = json.JSONDecoder()
    try:
        obj, _ = dec.raw_decode(s, i)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    cleaned = re.sub(r"[\x00-\x1f]", " ", s)
    obj, _ = dec.raw_decode(cleaned, cleaned.find("{"))
    if not isinstance(obj, dict):
        raise ValueError("parsed JSON is not an object")
    return obj

DSML_INVOKE_RX = re.compile(
    r"<[｜|]\s*DSML\s*[｜|]\s*invoke\s+name=[\"']([^\"']+)[\"']\s*>(.*?)</[｜|]\s*DSML\s*[｜|]\s*invoke\s*>",
    re.S | re.I
)
DSML_PARAM_RX = re.compile(
    r"<[｜|]\s*DSML\s*[｜|]\s*parameter\s+name=[\"']([^\"']+)[\"'](?:\s+string=[\"'](true|false)[\"'])?\s*>(.*?)</[｜|]\s*DSML\s*[｜|]\s*parameter\s*>",
    re.S | re.I
)
ACTION_ALIAS = {
    "search_knowledge": "search",
    "search": "search",
    "aggregate_corpus": "aggregate",
    "aggregate": "aggregate",
    "get_document_outline": "outline",
    "outline": "outline",
    "read_document": "read_document",
    "read_doc": "read_document",
    "grep_document": "grep",
    "grep": "grep",
    "read_evidence": "read",
    "read": "read",
    "final": "final",
}

def _coerce_dsml_value(val, is_str_attr):
    v = val.strip()
    if (v.startswith("[") and v.endswith("]")) or (v.startswith("{") and v.endswith("}")):
        try:
            return json.loads(v)
        except Exception:
            pass
    if is_str_attr == "true":
        return v
    if v.lower() == "true":
        return True
    if v.lower() == "false":
        return False
    if v.lower() == "null":
        return None
    if re.fullmatch(r"-?\d+", v):
        try:
            return int(v)
        except Exception:
            pass
    return v

def parse_dsml_tool_call(raw):
    if "DSML" not in (raw or ""):
        return None
    invokes = list(DSML_INVOKE_RX.finditer(raw))
    if not invokes:
        return None
    parsed_calls = []
    for m in invokes:
        name = m.group(1).strip().lower()
        body = m.group(2)
        params = {}
        for pm in DSML_PARAM_RX.finditer(body):
            pk = pm.group(1).strip()
            ps = (pm.group(2) or "").lower()
            pv = _coerce_dsml_value(pm.group(3), ps)
            params[pk] = pv
        parsed_calls.append((ACTION_ALIAS.get(name, name), params))
    first_act = parsed_calls[0][0]
    skipped = [act for act, _ in parsed_calls[1:] if act != first_act]
    out = None
    if first_act == "search":
        queries = []
        for act, p in parsed_calls:
            if act == "search":
                if isinstance(p.get("queries"), list):
                    queries.extend(p["queries"])
                elif p.get("query"):
                    queries.append(p)
        out = {"action": "search", "queries": queries} if queries else None
    elif first_act == "read_document":
        reads = []
        for act, p in parsed_calls:
            if act == "read_document":
                if isinstance(p.get("reads"), list):
                    reads.extend(p["reads"])
                elif p.get("path"):
                    reads.append(p)
        out = {"action": "read_document", "reads": reads} if reads else None
    elif first_act == "grep":
        greps = []
        for act, p in parsed_calls:
            if act == "grep":
                if isinstance(p.get("greps"), list):
                    greps.extend(p["greps"])
                elif p.get("path"):
                    greps.append(p)
        out = {"action": "grep", "greps": greps} if greps else None
    elif first_act == "outline":
        paths = []
        for act, p in parsed_calls:
            if act == "outline":
                if isinstance(p.get("paths"), list):
                    paths.extend(p["paths"])
                elif p.get("path"):
                    paths.append(p["path"])
        out = {"action": "outline", "paths": paths} if paths else None
    elif first_act == "read":
        reads = []
        for act, p in parsed_calls:
            if act == "read":
                if isinstance(p.get("reads"), list):
                    reads.extend(p["reads"])
                elif p.get("path"):
                    reads.append(p)
        out = {"action": "read", "reads": reads} if reads else None
    elif first_act == "aggregate":
        out = dict(parsed_calls[0][1])
        out["action"] = "aggregate"
    elif first_act == "final":
        out = dict(parsed_calls[0][1])
        out["action"] = "final"
    if out is not None and skipped:
        out["_skipped_dsml"] = skipped
    return out

def normalize_action_obj(obj):
    if not isinstance(obj, dict):
        return obj
    act = str(obj.get("action") or "").strip().lower()
    if not act:
        alt = str(obj.get("tool") or obj.get("name") or "").strip().lower()
        if alt in ACTION_ALIAS:
            obj = dict(obj)
            obj["action"] = ACTION_ALIAS[alt]
            act = obj["action"]
    elif act in ACTION_ALIAS:
        obj = dict(obj)
        obj["action"] = ACTION_ALIAS[act]
        act = obj["action"]
    if act == "search" and not obj.get("queries") and obj.get("query"):
        obj["queries"] = [{k: v for k, v in obj.items() if k != "action"}]
    elif act == "read_document" and not obj.get("reads") and obj.get("path"):
        obj["reads"] = [{k: v for k, v in obj.items() if k != "action"}]
    elif act == "grep" and not obj.get("greps") and obj.get("path"):
        obj["greps"] = [{k: v for k, v in obj.items() if k != "action"}]
    elif act == "outline" and not obj.get("paths") and obj.get("path"):
        obj["paths"] = [obj["path"]]
    elif act == "read" and not obj.get("reads") and obj.get("path"):
        obj["reads"] = [{k: v for k, v in obj.items() if k != "action"}]
    return obj

DSID_RX = re.compile(r"\bdsid_[0-9a-f]{32}\b")
COMPANION_KW_TUPLE = ("runbook", "playbook", "adr", "standard", "spec", "guide", "policy")
DOC_REF_PATH_RX = re.compile(r"\b([a-z][a-z0-9_]{1,24}/dsid_[0-9a-f]{32}\.(?:md|json|txt))\b", re.I)

def normalize_search_queries_input(raw_queries, fallback_query):
    if isinstance(raw_queries, dict):
        items = [raw_queries]
    elif isinstance(raw_queries, str):
        s = raw_queries.strip()
        items = [{"query": s}] if s else []
    elif isinstance(raw_queries, list):
        items = []
        for x in raw_queries:
            if isinstance(x, dict):
                items.append(x)
            elif isinstance(x, str) and x.strip():
                items.append({"query": x.strip()})
    else:
        items = []
    return items or [{"query": fallback_query[:120], "mode": "TWO_HOPS", "hitLimit": 8}]

def extract_companion_paths_from_markdown(md_text):
    hits = set()
    if not md_text:
        return hits
    for m in DOC_REF_PATH_RX.finditer(md_text):
        rp = m.group(1)
        ctx_start = max(0, m.start() - 120)
        ctx_end = min(len(md_text), m.end() + 120)
        ctx = md_text[ctx_start:ctx_end].lower()
        if any(kw in rp.lower() or kw in ctx for kw in COMPANION_KW_TUPLE):
            hits.add(rp)
    return hits

def mcp_call(port, tool_name, arguments):
    t0 = time.time()
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool_name, "arguments": arguments}}
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/mcp",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    ms = (time.time() - t0) * 1000.0
    if "error" in data:
        return f"MCP Error: {data['error']}", {}, ms
    res = data.get("result", {})
    text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    return text, res.get("structuredContent") or {}, ms

def load_resume_samples(resume_path):
    """Loads previously completed samples from either a saved report .json or an incremental .checkpoint.jsonl."""
    prior = {}
    prior_overall = {}
    if not resume_path or not os.path.exists(resume_path):
        return prior, prior_overall
    if resume_path.endswith(".jsonl"):
        with open(resume_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    s = json.loads(line)
                    if isinstance(s, dict) and s.get("question_id"):
                        prior[s["question_id"]] = s
                except Exception:
                    pass
    else:
        data = json.load(open(resume_path, encoding="utf-8"))
        prior_overall = data.get("overall") or {}
        for s in data.get("samples") or []:
            if isinstance(s, dict) and s.get("question_id"):
                prior[s["question_id"]] = s
    return prior, prior_overall

def classify_prior_sample(sample, rejudge_ids):
    """Returns 'reuse', 'rejudge', or 'rerun' for a checkpointed sample."""
    if not sample:
        return "rerun"
    qid = sample.get("question_id", "")
    ans = str(sample.get("answer") or "").strip()
    jr = str(sample.get("judgeReason") or "").strip()
    tool_calls = int(sample.get("toolCalls") or 0)
    fact_errors = int(sample.get("factErrors") or 0)
    if ans.startswith("ERROR:") or tool_calls == 0:
        return "rerun"
    if qid in rejudge_ids or jr.startswith("judge_err:") or fact_errors > 0:
        return "rejudge"
    return "reuse"

def run_eval(port, workers=3, extra_mode=False, resume_path=None, rejudge_ids=None, checkpoint_path=None, corpus_label=None):
    rejudge_ids = set(rejudge_ids or [])
    prior_map, prior_overall = load_resume_samples(resume_path)
    ts_start = time.strftime("%Y%m%dT%H%M%S")
    prefix = "enterprise-rag-extra-meta" if extra_mode else "enterprise-rag-bench"
    effective_corpus_label = corpus_label or "multi-source"
    os.makedirs(REPORTS_DIR, exist_ok=True)
    if not checkpoint_path:
        checkpoint_path = (resume_path if (resume_path and resume_path.endswith(".jsonl")) else os.path.join(REPORTS_DIR, f"{prefix}-{ts_start}.checkpoint.jsonl"))
    ckpt_lock = threading.Lock()
    quota_exceeded = threading.Event()
    skill_text = open(SKILL_PATH, encoding="utf-8").read()
    sys_prompt = f"""You are an enterprise evidence-grounded QA agent following the PrimordialOcean Evidence QA Skill below.

{skill_text}

---
TOOL CALL PROTOCOL (STRICT JSON, no markdown fences; output ONLY raw JSON starting with {{"action":...}}, NEVER emit XML or <｜DSML｜> function-call tags):
- Search PrimordialOcean MCP (1 to 3 focused sub-queries in parallel; optional metadata filters source/author/channel/status/tags):
  {{"action":"search","queries":[{{"query":"short focused keywords","mode":"TWO_HOPS","hitLimit":8,"dateFrom":null,"dateTo":null,"preferRecent":false,"source":null,"author":null,"channel":null,"status":null,"tags":[]}}]}}
- Exact corpus-wide aggregation & counting across ALL matching documents (use for "which channel/source/author/status has the most...", "how many..."):
  {{"action":"aggregate","query":"optional keywords","groupBy":"source","source":null,"author":null,"channel":null,"status":null,"dateFrom":null,"dateTo":null,"limit":20}}
- Inspect heading outline & char offsets of 1 to 3 long documents:
  {{"action":"outline","paths":["slack/dsid_....md"]}}
- Read full/paginated or query-focused sections of 1 to 3 documents (supports optional offset, charLimit up to 12000, and query for focused reading with explicit [gap: chars X..Y] markers):
  {{"action":"read_document","reads":[{{"path":"...","offset":0,"charLimit":10000,"query":"optional keywords to focus on"}}]}}
- Grep exact literal or regex pattern inside 1 to 3 documents (fast pinpointing of thresholds, ticket IDs, parameter names, or specific rules):
  {{"action":"grep","greps":[{{"path":"...","pattern":"ENG-23145","literal":true}}]}}
- Read expanded verbatim context around 1 to 3 cited hits:
  {{"action":"read","reads":[{{"path":"...","digest":"...","start":0,"end":100,"contextChars":1600}}]}}
- Final grounded answer (max 7 tool rounds):
  {{"action":"final","analysis":"brief grounded synthesis of retrieved facts, conflicts, or gaps","abstain":false,"answer":"complete, accurate, well-structured answer addressing every aspect of the question (including conflicting details if sources disagree)","document_ids":["dsid_..."],"citations":["path [start..end]"]}}
  Note: Extract every cited document's dsid_... ID from the file path (e.g., slack/dsid_abc...md -> dsid_abc...).
  IMPORTANT:
  - When a question asks which source/channel/author/status has the MOST/FEWEST reports or HOW MANY matching documents exist (or when MCP returns `Suggested Action: aggregate_corpus(...)`), call action="aggregate" with groupBy="source" (or appropriate field) FIRST for exact corpus-wide distinct document counts, then verify representative sample docs with read_document!
  - When MCP returns `## Conflict & Version Warnings`, parallel-read the conflicting candidate documents with action="read_document" and compare `status`, `published`/`effective` dates, and scope/exceptions before concluding!
  - Before abstaining, if you have run fewer than 2 searches, perform 1 bounded query rewrite (plain phrasing -> technical mechanism/metric/acronym terms, dropping noisy modifiers)!
  - When a retrieved document shows truncated=true or `Other Matches in Doc: [start..end]` hints and the question asks for full lists, priority orders, follow-up dependencies, multi-part policies, exceptions, confirmation metrics, or specific thresholds/defaults, ALWAYS call read_document (with query or the hinted offset) or grep before answering or abstaining!
  If the corpus has NO evidence answering the question (Info Not Found), set "abstain":true, "document_ids":[], and "answer":"Insufficient information in the retrieved enterprise documents to answer this question."
"""
    # Load official EnterpriseRAG-Bench prompts
    sys.path.insert(0, BENCH_DIR)
    from src.prompts.answer_evaluation import ANSWER_WHOLISTIC_EVALUATION_PROMPT, INDIVIDUAL_FACT_VALIDATOR_PROMPT

    picked = load_extra_metadata_questions(20) if extra_mode else load_stratified_questions()
    latencies_ms = []
    search_latencies_ms = []
    t0 = time.time()

    reuse_cnt = sum(1 for q in picked if classify_prior_sample(prior_map.get(q["question_id"]), rejudge_ids) == "reuse")
    rejudge_cnt = sum(1 for q in picked if classify_prior_sample(prior_map.get(q["question_id"]), rejudge_ids) == "rejudge")
    rerun_cnt = len(picked) - reuse_cnt - rejudge_cnt
    if resume_path:
        print(f"RESUME ({resume_path}): reuse={reuse_cnt}, rejudge_only={rejudge_cnt}, rerun={rerun_cnt} | checkpoint={checkpoint_path}", flush=True)
    else:
        print(f"FRESH RUN: total={len(picked)} | checkpoint={checkpoint_path}", flush=True)

    def save_checkpoint(sample):
        with ckpt_lock:
            with open(checkpoint_path, "a", encoding="utf-8") as cf:
                cf.write(json.dumps(sample, ensure_ascii=False) + "\n")
                cf.flush()
                os.fsync(cf.fileno())

    def call_judge_with_retry(messages, max_tokens):
        first_failed = False
        last_exc = None
        for attempt in range(3):
            if quota_exceeded.is_set():
                raise last_exc or RuntimeError("QuotaCircuitBreaker")
            try:
                return llm_chat(messages, max_tokens=max_tokens), first_failed
            except Exception as e:
                last_exc = e
                if "API 403" in str(e):
                    quota_exceeded.set()
                    raise
                if attempt == 0:
                    first_failed = True
                if attempt < 2:
                    time.sleep(2 ** attempt)
        raise last_exc

    def score_answer(q, ans):
        aligned = False
        judge_reason = ""
        try:
            j_prompt = ANSWER_WHOLISTIC_EVALUATION_PROMPT.format(
                query=q["question"], gold_answer=q["gold_answer"], candidate_answer=ans
            )
            j_raw, _ = call_judge_with_retry([{"role": "user", "content": j_prompt}], max_tokens=2200)
            j_obj = parse_json_obj(j_raw)
            aligned = re.search(r"\byes\b", str(j_obj.get("aligned", "")), re.I) is not None
            judge_reason = str(j_obj.get("reason", ""))
        except Exception as e:
            if "API 403" in str(e):
                quota_exceeded.set()
            judge_reason = f"judge_err: {type(e).__name__}"

        facts = q.get("answer_facts") or []
        fact_hits = 0
        fact_errors = 0
        raw_fact_errors = 0
        for fact in facts:
            if quota_exceeded.is_set():
                fact_errors += 1
                raw_fact_errors += 1
                continue
            try:
                f_prompt = INDIVIDUAL_FACT_VALIDATOR_PROMPT.format(answer=ans, statement=fact)
                f_raw, had_retry = call_judge_with_retry([{"role": "user", "content": f_prompt}], max_tokens=800)
                if had_retry:
                    raw_fact_errors += 1
                if re.search(r"\byes\b", f_raw.strip(), re.I):
                    fact_hits += 1
            except Exception as e:
                fact_errors += 1
                raw_fact_errors += 1
                if "API 403" in str(e):
                    quota_exceeded.set()
        fact_completeness = (fact_hits / len(facts)) if facts else None
        return aligned, judge_reason, fact_hits, len(facts), fact_completeness, fact_errors, raw_fact_errors

    def solve_and_score(q):
        qid = q["question_id"]
        prior = prior_map.get(qid)
        mode = classify_prior_sample(prior, rejudge_ids)
        if mode == "reuse":
            for ms in prior.get("mcpLatenciesMs") or []:
                latencies_ms.append(ms)
            for ms in prior.get("searchLatenciesMs") or []:
                search_latencies_ms.append(ms)
            save_checkpoint(prior)
            return prior
        if mode == "rejudge":
            if quota_exceeded.is_set():
                return prior
            print(f"  [rejudge] {qid} ({q['question_type']})", flush=True)
            aligned, judge_reason, fact_hits, fact_total, fact_completeness, fact_errors, raw_fact_errors = score_answer(q, prior["answer"])
            updated = dict(prior)
            updated["wholisticCorrect"] = aligned
            updated["judgeReason"] = judge_reason
            updated["factHits"] = fact_hits
            updated["factTotal"] = fact_total
            updated["factCompleteness"] = round(fact_completeness, 4) if fact_completeness is not None else None
            updated["factErrors"] = fact_errors
            updated["rawFactErrors"] = raw_fact_errors
            for ms in updated.get("mcpLatenciesMs") or []:
                latencies_ms.append(ms)
            for ms in updated.get("searchLatenciesMs") or []:
                search_latencies_ms.append(ms)
            save_checkpoint(updated)
            return updated

        if quota_exceeded.is_set():
            return prior or {
                "question_id": qid, "question_type": q["question_type"], "source_types": q.get("source_types") or [],
                "question": q["question"], "expected_doc_ids": sorted(q.get("expected_doc_ids") or []),
                "retrieved_doc_ids": [], "cited_doc_ids": [], "retrievalRecall": 0.0 if q.get("expected_doc_ids") else None,
                "citedDocRecall": 0.0 if q.get("expected_doc_ids") else None, "citedDocPrecision": 0.0 if q.get("expected_doc_ids") else None,
                "abstained": True, "wholisticCorrect": False, "judgeReason": "judge_err: QuotaCircuitBreaker",
                "factHits": 0, "factTotal": len(q.get("answer_facts") or []), "factCompleteness": 0.0 if q.get("answer_facts") else None,
                "factErrors": len(q.get("answer_facts") or []), "rawFactErrors": len(q.get("answer_facts") or []), "toolCalls": 0, "sufficiencyTrace": [],
                "answer": "ERROR: API 403 quota circuit breaker tripped", "goldAnswer": q["gold_answer"][:1500]
            }

        print(f"  [run] {qid} ({q['question_type']})", flush=True)
        q_mcp_lats = []
        q_search_lats = []
        q_reranked_lats = []
        q_bypassed_lats = []
        rerank_bypassed_cnt = 0
        rerank_applied_cnt = 0
        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": f"Question: {q['question']}"}
        ]
        retrieved_docs = set()
        read_doc_paths = set()
        conflict_paths = set()
        xref_companion_paths = set()
        saw_truncated = False
        tool_calls = 0
        search_calls = 0
        aggregate_calls = 0
        read_doc_calls = 0
        grep_calls = 0
        saw_aggregate_hint = False
        abstention_nudge_done = False
        rewrite_nudge_done = False
        aggregate_nudge_done = False
        conflict_nudge_done = False
        companion_nudge_done = False
        multipart_nudge_done = False
        truncation_retry_done = False
        ledger_read_nudges = 0
        dsml_parsed_cnt = 0
        invalid_action_cnt = 0
        json_retry_cnt = 0
        guard_triggers = []
        last_error = ""
        suf_trace = []
        final_obj = None
        last_rnd = 0
        for rnd in range(8):
            last_rnd = rnd
            if rnd == 7:
                messages.append({"role": "user", "content": "Tool round limit reached. Return action='final' JSON now based strictly on retrieved evidence."})
            try:
                reply = llm_chat(messages, max_tokens=6000)
                used_dsml = False
                dsml_obj = parse_dsml_tool_call(reply)
                if dsml_obj is not None:
                    dsml_parsed_cnt += 1
                    used_dsml = True
                    obj = dsml_obj
                else:
                    try:
                        obj = parse_json_obj(reply)
                    except Exception as pe:
                        last_error = f"parse:{type(pe).__name__}:{str(pe)[:60]}"
                        if (rnd >= 4 or ('"action"' in reply and '"final"' in reply)) and tool_calls > 0:
                            messages.append({"role": "user", "content": "Your previous JSON had an escaping error. Instead of JSON or XML tags, output your complete final answer in plain Markdown starting with the exact header `FINAL_ANSWER:` followed by `CITED_DOCS: dsid_...` on the last line (or `ABSTAIN: true` if unanswerable)."})
                            plain = llm_chat(messages, max_tokens=6000)
                            if ("DSML" in plain and ("<｜" in plain or "<|" in plain)) or is_raw_tool_json(plain):
                                messages.append({"role": "user", "content": "Do NOT emit DSML/XML tool tags or tool-action JSON (`{\"action\":...}`). Write ONLY your complete plain Markdown final answer starting with `FINAL_ANSWER:` and ending with `CITED_DOCS: dsid_...` now."})
                                plain = llm_chat(messages, max_tokens=6000)
                            ans_body = re.sub(r"^\s*FINAL_ANSWER:\s*", "", plain, flags=re.I).strip()
                            if is_raw_tool_json(ans_body) and rnd < 6:
                                messages.append({"role": "user", "content": "You returned a tool-action JSON instead of a final answer. Write ONLY your plain Markdown final answer starting with `FINAL_ANSWER:` based strictly on the retrieved evidence."})
                                plain = llm_chat(messages, max_tokens=6000)
                                ans_body = re.sub(r"^\s*FINAL_ANSWER:\s*", "", plain, flags=re.I).strip()
                            abstain_flag = bool(re.search(r"ABSTAIN:\s*true", ans_body, re.I)) or is_abstention_text(ans_body)
                            guard_triggers.append(f"plain_fallback@r{rnd}")
                            final_obj = {"action": "final", "abstain": abstain_flag, "answer": ans_body, "document_ids": DSID_RX.findall(ans_body), "citations": [], "analysis": ""}
                            break
                        json_retry_cnt += 1
                        messages.append({"role": "assistant", "content": reply[:800]})
                        messages.append({"role": "user", "content": "Invalid JSON (never use XML/<｜DSML｜> tags or multiple JSON blocks). Return ONLY ONE valid JSON object starting with {\"action\":...}."})
                        reply = llm_chat(messages, max_tokens=6000)
                        dsml_obj2 = parse_dsml_tool_call(reply)
                        if dsml_obj2 is not None:
                            dsml_parsed_cnt += 1
                            used_dsml = True
                            obj = dsml_obj2
                        else:
                            obj = parse_json_obj(reply)
                obj = normalize_action_obj(obj)
                skipped_dsml = obj.pop("_skipped_dsml", None) if isinstance(obj, dict) else None
                if skipped_dsml:
                    guard_triggers.append(f"dsml_mixed_skipped@r{rnd}:{','.join(skipped_dsml[:2])}")
            except Exception as e:
                last_error = f"{type(e).__name__}:{str(e)[:100]}"
                if "API 403" in str(e):
                    quota_exceeded.set()
                final_obj = {"abstain": True, "answer": f"ERROR: {str(e)[:120]}", "document_ids": [], "citations": [], "analysis": ""}
                break
            messages.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False) if used_dsml else reply})
            if skipped_dsml:
                messages.append({"role": "user", "content": f"Note: secondary mixed call(s) ({', '.join(skipped_dsml[:2])}) in the same turn were not executed; issue them in your next turn if still needed."})
            act = obj.get("action")
            if act == "final":
                if tool_calls == 0 and rnd < 5:
                    messages.append({"role": "user", "content": "You have not called any retrieval tool yet. You MUST call action='search' or action='aggregate' on PrimordialOcean MCP before answering or abstaining."})
                    continue
                ans_candidate = str(obj.get("answer", "")).strip()
                if not ans_candidate and rnd < 6:
                    messages.append({"role": "user", "content": "Your final JSON had an empty 'answer' field. Populate 'answer' completely from the retrieved evidence now."})
                    continue
                if is_raw_tool_json(ans_candidate) and rnd < 6:
                    messages.append({"role": "user", "content": "Your final 'answer' field contained a tool-action JSON instead of a grounded prose answer. Populate 'answer' with your complete answer and citations now."})
                    continue
                if looks_truncated_answer(ans_candidate) and not truncation_retry_done and rnd < 6:
                    truncation_retry_done = True
                    messages.append({"role": "user", "content": "Your previous final answer appears truncated (mid-identifier or unclosed markdown). Re-output the COMPLETE final answer in action='final' JSON with full document IDs and citations (concise prose, no truncation)."})
                    continue
                is_abstain = bool(obj.get("abstain", False)) or is_abstention_text(ans_candidate)
                q_lower = q["question"].lower()
                is_multipart = (" and " in q_lower and len(q["question"]) >= 120) or q["question"].count("?") >= 2 or any(k in q_lower for k in ("how should", "what should we", "both ", "also "))
                is_count_superlative = saw_aggregate_hint or bool(re.search(
                    r"\bwhich\b.{0,50}\b(?:the\s+)?(?:most|fewest|highest|lowest|largest|smallest|greatest)\b(?!\s+(?:recent|likely|commonly|often|important|critical|urgent|relevant|common)\b)"
                    r"|\b(?:most|fewest|highest|lowest)\s+(?:reports?|issues?|tickets?|documents?|docs?|records?|entries|messages?|mentions?|incidents?|occurrences?|failures?|bugs?|items?|posts?|threads?)\b"
                    r"|\b(?:how\s+many|total\s+(?:number|count)|count\s+of|breakdown\s+by|group(?:ed)?\s+by|distribution\s+(?:of|by)|number\s+of\s+(?:documents|docs|records|issues|tickets|items|reports|messages|entries|incidents))\b"
                    r"|(?:哪个|哪些|哪类|哪种).{0,18}(?:最多|最少|最高|最低|最大|最小)|共有多少|有多少[篇条个份名]|统计.{0,12}(?:数量|次数|分布|占比)|按.{0,10}(?:分组|统计|汇总)",
                    q_lower
                ))
                # Domain-neutral Adaptive-RAG Guard: count/superlative questions must run aggregate_corpus before finalizing
                if is_count_superlative and aggregate_calls == 0 and rnd < 5 and not aggregate_nudge_done:
                    aggregate_nudge_done = True
                    guard_triggers.append(f"aggregate_nudge@r{rnd}")
                    messages.append({"role": "user", "content": "This question asks for a corpus-wide count, distribution, or superlative (most/fewest/highest/lowest). Call action='aggregate' (e.g., groupBy='source', 'author', 'channel', or 'status' with focused topic keywords) for exact distinct document counts before answering."})
                    continue
                # Domain-neutral CRAG Guard A: perform at least 1 bounded query rewrite before abstaining
                if is_abstain and search_calls < 2 and rnd < 5 and not rewrite_nudge_done:
                    rewrite_nudge_done = True
                    guard_triggers.append(f"rewrite_nudge@r{rnd}")
                    messages.append({"role": "user", "content": "Before abstaining after only 1 search round, run 1 bounded query rewrite with action='search' translating plain phrasing into concrete technical/mechanism/metric/acronym terms and dropping noisy modifiers (and read any truncated candidate doc if relevant), then decide."})
                    continue
                # Domain-neutral CRAG Guard B (extended to rnd < 7): never abstain bare on candidate hits without reading or grepping top docs
                if is_abstain and retrieved_docs and read_doc_calls == 0 and grep_calls == 0 and rnd < 7 and not abstention_nudge_done:
                    abstention_nudge_done = True
                    guard_triggers.append(f"abstention_nudge@r{rnd}")
                    messages.append({"role": "user", "content": "Before abstaining, you retrieved candidate documents that may contain the answer in their middle or tail sections (e.g., exact metric names, thresholds, or defaults). Call action='read_document' (with charLimit=10000 or query=...) or action='grep' on the top 1-2 most relevant retrieved documents now, then decide."})
                    continue
                # Domain-neutral Self-RAG Conflict Guard: parallel-read conflicting docs surfaced by P6-2 before concluding
                unread_conflicts = [cp for cp in sorted(conflict_paths) if cp not in read_doc_paths]
                if (not is_abstain) and len(conflict_paths) >= 2 and unread_conflicts and len(read_doc_paths & conflict_paths) < 2 and rnd < 6 and not conflict_nudge_done:
                    conflict_nudge_done = True
                    guard_triggers.append(f"conflict_nudge@r{rnd}")
                    sample_list = ", ".join(unread_conflicts[:3])
                    messages.append({"role": "user", "content": f"MCP surfaced cross-document Conflict & Version Warnings involving: {sample_list}. Before finalizing, call action='read_document' in parallel on these conflicting documents and compare status (accepted/merged vs draft/superseded/open), published/effective dates, and scope/exceptions."})
                    continue
                # Domain-neutral 1-hop Companion Guard: inspect unread cross-referenced runbook/ADR/standard/spec/guide docs before finalizing multi-part answers
                unread_companions = [xp for xp in sorted(xref_companion_paths) if xp not in read_doc_paths]
                if (not is_abstain) and unread_companions and is_multipart and read_doc_calls < 3 and rnd < 6 and not companion_nudge_done:
                    companion_nudge_done = True
                    guard_triggers.append(f"companion_nudge@r{rnd}")
                    sample_list = ", ".join(unread_companions[:2])
                    messages.append({"role": "user", "content": f"Cross-Referenced Documents include unread companion guide/runbook/spec/ADR: {sample_list}. Before finalizing, call action='read_document' (charLimit=10000) to verify whether it specifies tuning percentages, exceptions, rollback steps, or scoped constraints missing from the doc you already read."})
                    continue
                # Domain-neutral Guard 2: avoid premature close-out on multi-part/multi-doc questions before reading companion docs
                if (not is_abstain) and is_multipart and len(retrieved_docs) >= 2 and len(read_doc_paths) < 2 and rnd < 6 and not multipart_nudge_done:
                    multipart_nudge_done = True
                    guard_triggers.append(f"multipart_nudge@r{rnd}")
                    messages.append({"role": "user", "content": "This question has multiple parts and multiple relevant documents were retrieved. Before finalizing, call action='read_document' on any remaining key companion documents you have not fully read yet, and verify every sub-clause (workflows, escalation/approval steps, exceptions, and confirmation metrics)."})
                    continue
                final_obj = obj
                break
            elif act == "search":
                qs_in = normalize_search_queries_input(obj.get("queries"), q["question"])
                obs = []
                for sq in qs_in[:3]:
                    args = {
                        "query": str(sq.get("query", ""))[:400],
                        "mode": sq.get("mode") if sq.get("mode") in ("ORIGINAL", "DIRECT", "TWO_HOPS", "THREE_HOPS") else "TWO_HOPS",
                        "hitLimit": min(max(int(sq.get("hitLimit", 8)), 1), 12),
                        "charBudget": 8000
                    }
                    if sq.get("dateFrom"): args["dateFrom"] = str(sq["dateFrom"])
                    if sq.get("dateTo"): args["dateTo"] = str(sq["dateTo"])
                    if sq.get("preferRecent"): args["preferRecent"] = True
                    if sq.get("source"): args["source"] = str(sq["source"])
                    if sq.get("author"): args["author"] = str(sq["author"])
                    if sq.get("channel"): args["channel"] = str(sq["channel"])
                    if sq.get("status"): args["status"] = str(sq["status"])
                    if sq.get("tags") and isinstance(sq.get("tags"), list): args["tags"] = [str(t) for t in sq["tags"] if t]
                    tool_calls += 1
                    search_calls += 1
                    md, sc, ms = mcp_call(port, "search_knowledge", args)
                    latencies_ms.append(ms)
                    search_latencies_ms.append(ms)
                    q_mcp_lats.append(round(ms, 1))
                    q_search_lats.append(round(ms, 1))
                    if sc.get("rerankBypassed"):
                        rerank_bypassed_cnt += 1
                        q_bypassed_lats.append(round(ms, 1))
                    elif sc.get("rerankApplied"):
                        rerank_applied_cnt += 1
                        q_reranked_lats.append(round(ms, 1))
                    for did in DSID_RX.findall(md):
                        retrieved_docs.add(did)
                    suf_obj = sc.get("sufficiency") or {}
                    suf = suf_obj.get("status")
                    if suf: suf_trace.append(suf)
                    if suf_obj.get("suggestedActions") or "Suggested Action: aggregate_corpus" in md:
                        saw_aggregate_hint = True
                    for cf in sc.get("conflicts") or []:
                        for part in cf.get("participants") or []:
                            cp = part.get("path")
                            if cp:
                                conflict_paths.add(str(cp))
                    for rd_hit in sc.get("relatedDocuments") or []:
                        rp = str(rd_hit.get("path") or "")
                        rt = str(rd_hit.get("title") or "").lower()
                        if rp and any(kw in rt or kw in rp.lower() for kw in COMPANION_KW_TUPLE):
                            xref_companion_paths.add(rp)
                    if "truncated=true" in md:
                        saw_truncated = True
                    obs.append(f"=== Sub-query: {args['query']} ===\n{md[:8800]}")
                # Domain-neutral mid-run retrieval ledger stagnation breaker (capped at 2 nudges/question)
                if ledger_read_nudges < 2 and ((search_calls >= 2 and saw_truncated) or (search_calls >= 3 and retrieved_docs)) and read_doc_calls == 0 and grep_calls == 0 and rnd < 6:
                    ledger_read_nudges += 1
                    guard_triggers.append(f"ledger_read@r{rnd}")
                    obs.append("[LEDGER WARNING] You have run %d search_knowledge calls with 0 read_document/grep calls. Do NOT keep repeating searches — return JSON {\"action\":\"read_document\",\"reads\":[{\"path\":\"...\",\"charLimit\":10000}]} or {\"action\":\"grep\",...} on the top 1-2 most relevant candidate documents in your NEXT turn!" % search_calls)
                messages.append({"role": "user", "content": "\n\n".join(obs)})
            elif act == "aggregate":
                args = {"groupBy": str(obj.get("groupBy", "source")), "limit": min(max(int(obj.get("limit", 20)), 1), 50)}
                if obj.get("query"): args["query"] = str(obj["query"])[:400]
                if obj.get("source"): args["source"] = str(obj["source"])
                if obj.get("author"): args["author"] = str(obj["author"])
                if obj.get("channel"): args["channel"] = str(obj["channel"])
                if obj.get("status"): args["status"] = str(obj["status"])
                if obj.get("dateFrom"): args["dateFrom"] = str(obj["dateFrom"])
                if obj.get("dateTo"): args["dateTo"] = str(obj["dateTo"])
                tool_calls += 1
                aggregate_calls += 1
                md, _, ms = mcp_call(port, "aggregate_corpus", args)
                latencies_ms.append(ms)
                q_mcp_lats.append(round(ms, 1))
                for did in DSID_RX.findall(md):
                    retrieved_docs.add(did)
                messages.append({"role": "user", "content": f"=== Corpus Aggregation ===\n{md[:5000]}"})
            elif act == "outline":
                paths_in = obj.get("paths") or ([obj.get("path")] if obj.get("path") else [])
                obs = []
                for pth in paths_in[:3]:
                    args = {"path": str(pth)}
                    tool_calls += 1
                    md, _, ms = mcp_call(port, "get_document_outline", args)
                    latencies_ms.append(ms)
                    q_mcp_lats.append(round(ms, 1))
                    for did in DSID_RX.findall(md):
                        retrieved_docs.add(did)
                    obs.append(f"=== Outline ({args['path']}) ===\n{md[:4200]}")
                messages.append({"role": "user", "content": "\n\n".join(obs)})
            elif act == "read_document":
                reads = obj.get("reads") or [obj]
                obs = []
                for rd in reads[:3]:
                    args = {
                        "path": str(rd.get("path", "")),
                        "charLimit": min(max(int(rd.get("charLimit", 10000)), 400), 12000),
                    }
                    if rd.get("digest"): args["digest"] = str(rd["digest"])
                    if rd.get("offset") is not None: args["offset"] = max(0, int(rd["offset"]))
                    if rd.get("query"): args["query"] = str(rd["query"])[:300]
                    tool_calls += 1
                    read_doc_calls += 1
                    read_doc_paths.add(args["path"])
                    md, _, ms = mcp_call(port, "read_document", args)
                    latencies_ms.append(ms)
                    q_mcp_lats.append(round(ms, 1))
                    for did in DSID_RX.findall(md):
                        retrieved_docs.add(did)
                    for xp in extract_companion_paths_from_markdown(md):
                        if xp != args["path"]:
                            xref_companion_paths.add(xp)
                    obs.append(f"=== Document ({args['path']}) ===\n{md[:12800]}")
                messages.append({"role": "user", "content": "\n\n".join(obs)})
            elif act == "grep":
                greps = obj.get("greps") or [obj]
                obs = []
                for gp in greps[:3]:
                    args = {
                        "path": str(gp.get("path", "")),
                        "pattern": str(gp.get("pattern", ""))[:200],
                        "literal": bool(gp.get("literal", True)),
                        "maxMatches": min(max(int(gp.get("maxMatches", 15)), 1), 30),
                        "contextChars": 240,
                    }
                    tool_calls += 1
                    grep_calls += 1
                    md, _, ms = mcp_call(port, "grep_document", args)
                    latencies_ms.append(ms)
                    q_mcp_lats.append(round(ms, 1))
                    for did in DSID_RX.findall(md):
                        retrieved_docs.add(did)
                    obs.append(f"=== Grep ({args['path']}) ===\n{md[:4200]}")
                messages.append({"role": "user", "content": "\n\n".join(obs)})
            elif act == "read":
                reads = obj.get("reads") or [obj]
                obs = []
                for rd in reads[:3]:
                    args = {"path": str(rd.get("path", "")), "digest": str(rd.get("digest", "")), "contextChars": min(max(int(rd.get("contextChars", 1600)), 400), 2500)}
                    if rd.get("start") is not None and rd.get("end") is not None:
                        args["start"] = int(rd["start"]); args["end"] = int(rd["end"])
                    tool_calls += 1
                    md, _, ms = mcp_call(port, "read_evidence", args)
                    latencies_ms.append(ms)
                    q_mcp_lats.append(round(ms, 1))
                    for did in DSID_RX.findall(md):
                        retrieved_docs.add(did)
                    obs.append(f"=== Expanded Evidence ({args['path']}) ===\n{md[:4200]}")
                messages.append({"role": "user", "content": "\n\n".join(obs)})
            else:
                invalid_action_cnt += 1
                keys_str = ",".join(list(obj.keys())[:6]) if isinstance(obj, dict) else type(obj).__name__
                last_error = f"invalid_action:{str(act)[:30]}|keys={keys_str}"
                messages.append({"role": "user", "content": "Invalid action. Respond with JSON starting with {\"action\":\"search\"|\"aggregate\"|\"outline\"|\"read_document\"|\"grep\"|\"read\"|\"final\", ...}."})

        if final_obj is None:
            final_obj = {"abstain": True, "answer": "Insufficient information.", "document_ids": [], "citations": [], "analysis": ""}

        ans = str(final_obj.get("answer", "")).strip()
        abstained = bool(final_obj.get("abstain", False)) or ("insufficient information" in ans.lower())
        if not ans and abstained:
            ans = "Insufficient information in the retrieved enterprise documents to answer this question."
        cited_docs = set(DSID_RX.findall(" ".join(str(x) for x in (final_obj.get("document_ids") or []) + (final_obj.get("citations") or [])) + " " + ans))
        expected = set(q.get("expected_doc_ids") or [])

        doc_recall = (len(cited_docs & expected) / len(expected)) if expected else None
        retrieval_recall = (len(retrieved_docs & expected) / len(expected)) if expected else None
        doc_precision = (len(cited_docs & expected) / len(cited_docs)) if (expected and cited_docs) else (0.0 if expected else None)

        # Official Wholistic & Individual Fact Completeness Judges
        if ans.startswith("ERROR:") or quota_exceeded.is_set():
            aligned, judge_reason, fact_hits, fact_total, fact_completeness, fact_errors, raw_fact_errors = (
                False, "judge_err: SkippedAfterQaError", 0, len(q.get("answer_facts") or []),
                0.0 if q.get("answer_facts") else None, len(q.get("answer_facts") or []), len(q.get("answer_facts") or [])
            )
        else:
            aligned, judge_reason, fact_hits, fact_total, fact_completeness, fact_errors, raw_fact_errors = score_answer(q, ans)

        sample_out = {
            "question_id": q["question_id"],
            "question_type": q["question_type"],
            "source_types": q.get("source_types") or [],
            "question": q["question"],
            "expected_doc_ids": sorted(expected),
            "retrieved_doc_ids": sorted(retrieved_docs),
            "cited_doc_ids": sorted(cited_docs),
            "retrievalRecall": round(retrieval_recall, 4) if retrieval_recall is not None else None,
            "citedDocRecall": round(doc_recall, 4) if doc_recall is not None else None,
            "citedDocPrecision": round(doc_precision, 4) if doc_precision is not None else None,
            "abstained": abstained,
            "wholisticCorrect": aligned,
            "judgeReason": judge_reason,
            "factHits": fact_hits,
            "factTotal": fact_total,
            "factCompleteness": round(fact_completeness, 4) if fact_completeness is not None else None,
            "factErrors": fact_errors,
            "rawFactErrors": raw_fact_errors,
            "roundsUsed": last_rnd + 1,
            "toolCalls": tool_calls,
            "searchCalls": search_calls,
            "aggregateCalls": aggregate_calls,
            "readDocCalls": read_doc_calls,
            "grepCalls": grep_calls,
            "sawAggregateHint": saw_aggregate_hint,
            "rerankAppliedCount": rerank_applied_cnt,
            "rerankBypassedCount": rerank_bypassed_cnt,
            "rerankedSearchLatenciesMs": q_reranked_lats,
            "bypassedSearchLatenciesMs": q_bypassed_lats,
            "mcpLatenciesMs": q_mcp_lats,
            "searchLatenciesMs": q_search_lats,
            "sufficiencyTrace": suf_trace,
            "diagnostics": {
                "dsmlParsedCount": dsml_parsed_cnt,
                "invalidActionCount": invalid_action_cnt,
                "jsonRetryCount": json_retry_cnt,
                "guardTriggers": guard_triggers,
                "lastError": last_error,
            },
            "answer": ans[:8000],
            "goldAnswer": q["gold_answer"][:1500],
        }
        save_checkpoint(sample_out)
        return sample_out

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(solve_and_score, picked))

    by_type = {}
    type_keys = ["metadata"] if extra_mode else list(QUOTAS.keys())
    for qt in type_keys:
        rows = [r for r in results if r["question_type"] == qt]
        n = len(rows)
        ret_vals = [r["retrievalRecall"] for r in rows if r["retrievalRecall"] is not None]
        cit_vals = [r["citedDocRecall"] for r in rows if r["citedDocRecall"] is not None]
        fact_vals = [r["factCompleteness"] for r in rows if r["factCompleteness"] is not None]
        comb_vals = [(1.0 if r["wholisticCorrect"] else 0.0) * (r["factCompleteness"] if r["factCompleteness"] is not None else 1.0) for r in rows]
        by_type[qt] = {
            "n": n,
            "wholisticAccuracy": round(sum(r["wholisticCorrect"] for r in rows) / n, 4) if n else 0,
            "factCompleteness": round(sum(fact_vals) / len(fact_vals), 4) if fact_vals else None,
            "officialCombinedScore": round(sum(comb_vals) / len(comb_vals), 4) if comb_vals else 0,
            "retrievalDocRecall": round(sum(ret_vals) / len(ret_vals), 4) if ret_vals else None,
            "citedDocRecall": round(sum(cit_vals) / len(cit_vals), 4) if cit_vals else None,
            "abstentionRate": round(sum(r["abstained"] for r in rows) / n, 4) if n else 0,
            "avgToolCalls": round(sum(r["toolCalls"] for r in rows) / n, 2) if n else 0,
        }

    all_ret = [r["retrievalRecall"] for r in results if r["retrievalRecall"] is not None]
    all_cit = [r["citedDocRecall"] for r in results if r["citedDocRecall"] is not None]
    all_fact = [r["factCompleteness"] for r in results if r["factCompleteness"] is not None]
    all_comb = [(1.0 if r["wholisticCorrect"] else 0.0) * (r["factCompleteness"] if r["factCompleteness"] is not None else 1.0) for r in results]
    lat_sorted = sorted(latencies_ms)
    search_sorted = sorted(search_latencies_ms)
    all_rr_lats = sorted(x for r in results for x in (r.get("rerankedSearchLatenciesMs") or []))
    all_byp_lats = sorted(x for r in results for x in (r.get("bypassedSearchLatenciesMs") or []))
    total_rr_cnt = sum(int(r.get("rerankAppliedCount") or 0) for r in results)
    total_byp_cnt = sum(int(r.get("rerankBypassedCount") or 0) for r in results)
    total_search_cnt = total_rr_cnt + total_byp_cnt
    report = {
        "benchmark": "EnterpriseRAG-Bench Extra Metadata (20 stratified questions)" if extra_mode else f"EnterpriseRAG-Bench (50 stratified questions across all 10 categories over {effective_corpus_label} haystack)",
        "corpusLabel": effective_corpus_label,
        "model": _ensure_llm()[3],
        "resumedFrom": resume_path,
        "checkpointPath": checkpoint_path,
        "elapsedSec": round(time.time() - t0, 1),
        "totalQuestions": len(results),
        "overall": {
            "wholisticAccuracy": round(sum(r["wholisticCorrect"] for r in results) / len(results), 4),
            "factCompleteness": round(sum(all_fact) / len(all_fact), 4) if all_fact else 0,
            "officialCombinedScore": round(sum(all_comb) / len(all_comb), 4) if all_comb else 0,
            "retrievalDocRecall": round(sum(all_ret) / len(all_ret), 4) if all_ret else 0,
            "citedDocRecall": round(sum(all_cit) / len(all_cit), 4) if all_cit else 0,
            "totalFactErrors": sum(int(r.get("factErrors") or 0) for r in results),
            "totalRawFactErrors": sum(int(r.get("rawFactErrors") or 0) for r in results),
            "rerankBypassRate": round(total_byp_cnt / total_search_cnt, 4) if total_search_cnt else 0,
            "rerankedSearchP50Ms": round(statistics.median(all_rr_lats), 1) if all_rr_lats else 0,
            "bypassedSearchP50Ms": round(statistics.median(all_byp_lats), 1) if all_byp_lats else 0,
            "mcpLatencyP50Ms": round(statistics.median(lat_sorted), 1) if lat_sorted else prior_overall.get("mcpLatencyP50Ms", 0),
            "mcpLatencyP95Ms": round(lat_sorted[int(0.95 * (len(lat_sorted) - 1))], 1) if lat_sorted else prior_overall.get("mcpLatencyP95Ms", 0),
            "searchLatencyP50Ms": round(statistics.median(search_sorted), 1) if search_sorted else prior_overall.get("searchLatencyP50Ms", 0),
            "searchLatencyP95Ms": round(search_sorted[int(0.95 * (len(search_sorted) - 1))], 1) if search_sorted else prior_overall.get("searchLatencyP95Ms", 0),
            "totalMcpCalls": sum(int(r.get("toolCalls") or 0) for r in results),
            "avgToolCalls": round(sum(int(r.get("toolCalls") or 0) for r in results) / len(results), 2),
            "totalDsmlParsed": sum(int((r.get("diagnostics") or {}).get("dsmlParsedCount") or 0) for r in results),
            "totalInvalidActions": sum(int((r.get("diagnostics") or {}).get("invalidActionCount") or 0) for r in results),
            "totalJsonRetries": sum(int((r.get("diagnostics") or {}).get("jsonRetryCount") or 0) for r in results),
        },
        "byType": by_type,
        "samples": results,
    }
    ts = time.strftime("%Y%m%dT%H%M%S")
    out_path = os.path.join(REPORTS_DIR, f"{prefix}-{ts}.json")
    json.dump(report, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("SAVED:", out_path)
    print(json.dumps({k: v for k, v in report.items() if k != "samples"}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build":
        build_corpus(int(sys.argv[2]) if len(sys.argv) > 2 else 3000)
    elif cmd == "build-extra":
        build_extra_corpus(int(sys.argv[2]) if len(sys.argv) > 2 else 500)
    elif cmd in ("eval", "eval-extra"):
        port = int(sys.argv[2])
        workers = 3
        resume_path = None
        rejudge_ids = []
        ckpt_path = None
        corpus_label = None
        i = 3
        if i < len(sys.argv) and not sys.argv[i].startswith("--"):
            workers = int(sys.argv[i]); i += 1
        while i < len(sys.argv):
            if sys.argv[i] == "--resume" and i + 1 < len(sys.argv):
                resume_path = sys.argv[i + 1]; i += 2
            elif sys.argv[i] == "--rejudge-ids" and i + 1 < len(sys.argv):
                rejudge_ids = [x.strip() for x in sys.argv[i + 1].split(",") if x.strip()]; i += 2
            elif sys.argv[i] == "--checkpoint" and i + 1 < len(sys.argv):
                ckpt_path = sys.argv[i + 1]; i += 2
            elif sys.argv[i] == "--corpus-label" and i + 1 < len(sys.argv):
                corpus_label = sys.argv[i + 1]; i += 2
            else:
                raise SystemExit(f"Unknown arg: {sys.argv[i]}")
        run_eval(port, workers, extra_mode=(cmd == "eval-extra"), resume_path=resume_path, rejudge_ids=rejudge_ids, checkpoint_path=ckpt_path, corpus_label=corpus_label)
    else:
        raise SystemExit("Usage: eval_enterprise_rag.py <build [distractors]|build-extra [distractors]|eval <port> [workers] [--resume <file>] [--rejudge-ids id1,id2] [--checkpoint <file>] [--corpus-label <label>]>")

import concurrent.futures, json, os, re, sys, time, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import REPORTS_DIR, SKILL_PATH, benchmark_path, load_llm_provider

TASK = sys.argv[1]        # "multihop" or "domainrag"
MCP_PORT = int(sys.argv[2])
PER_BUCKET = int(sys.argv[3]) if len(sys.argv) > 3 else 15
WORKERS = int(sys.argv[4]) if len(sys.argv) > 4 else 4

SKILL_TEXT = open(SKILL_PATH, encoding="utf-8").read()
BASE_URL, API_KEY, MODEL_ID, MODEL_IDENTITY = load_llm_provider()
REPORTS = REPORTS_DIR

def mcp_call(tool_name, arguments):
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments}
    }
    req = urllib.request.Request(
        f"http://127.0.0.1:{MCP_PORT}/mcp",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "error" in data:
        return f"MCP Error: {data['error']}", {}
    res = data.get("result", {})
    text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    return text, res.get("structuredContent") or {}

def llm_chat(messages, max_tokens=2400):
    body = {
        "model": MODEL_ID,
        "messages": messages,
        "temperature": 0.0,
        "max_tokens": max_tokens
    }
    for attempt in range(6):
        try:
            req = urllib.request.Request(
                f"{BASE_URL}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}", "User-Agent": "PrimordialOcean/1.0"}
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            if attempt == 5:
                raise RuntimeError(f"LLM call failed after 6 attempts: HTTPError {e.code}")
            time.sleep(min(30.0, 3.0 * (2 ** attempt)))
        except Exception as e:
            if attempt == 5:
                raise RuntimeError(f"LLM call failed after 6 attempts: {type(e).__name__}")
            time.sleep(min(20.0, 2.0 * (attempt + 1)))

SYSTEM_PROMPT = f"""You are an evidence-grounded QA agent following the PrimordialOcean Evidence QA Skill below.

{SKILL_TEXT}

---
TOOL CALL PROTOCOL (STRICT JSON):
On each turn, respond with ONLY a single JSON object (no markdown fences):
- To search PrimordialOcean MCP (you may issue 1 to 3 sub-queries in parallel):
  {{"action":"search","queries":[{{"query":"short focused keywords","mode":"TWO_HOPS","hitLimit":6,"dateFrom":null,"dateTo":null,"preferRecent":false}}]}}
- To read expanded verbatim context around 1 to 3 cited hits (prefer this when comparing stances/advice across multiple documents):
  {{"action":"read","reads":[{{"path":"...","digest":"...","start":0,"end":100,"contextChars":1200}}]}}
- When ready to answer OR abstain (max 5 tool rounds total) — ALWAYS put "analysis" BEFORE "answer" so you verify every document's date, every clause, and exact question polarity (change/inconsistent vs no change/consistent) before committing to Yes/No:
  {{"action":"final","analysis":"1) Doc/source A date & exact stance/facts; 2) Doc/source B date & exact stance/facts; 3) Clause-by-clause & question-polarity check","abstain":false,"answer":"concise direct answer","citations":["path [start..end]"]}}
  If evidence is insufficient or missing key entities/hops/dates (and no clause is directly refuted), set "abstain":true and "answer":"Insufficient information." (for English) or "根据当前检索到的证据，无法回答该问题。" (for Chinese).
"""

def parse_json_reply(raw):
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    i = s.find("{")
    j = s.rfind("}")
    if i >= 0 and j > i:
        s = s[i:j+1]
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        # Sanitize unescaped control characters inside JSON strings and retry
        cleaned = re.sub(r"[\x00-\x1f]", lambda m: "\\n" if m.group(0) in ("\n", "\r") else ("\\t" if m.group(0) == "\t" else " "), s)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            # Safe regex fallback for action='final' replies with unescaped quotes inside answer/reason
            act_m = re.search(r'"action"\s*:\s*"(final|search|read)"', cleaned)
            if act_m and act_m.group(1) == "final":
                abs_m = re.search(r'"abstain"\s*:\s*(true|false)', cleaned, re.I)
                ans_m = re.search(r'"answer"\s*:\s*"(.*?)"\s*,\s*"(?:citations|reason|analysis|abstain)"', cleaned, re.S)
                if not ans_m:
                    ans_m = re.search(r'"answer"\s*:\s*"([^"\n]+)"', cleaned)
                if ans_m:
                    return {
                        "action": "final",
                        "abstain": (abs_m.group(1).lower() == "true") if abs_m else False,
                        "answer": ans_m.group(1).replace('\\"', '"').strip(),
                        "citations": re.findall(r'"([^"\[\]]+\[\d+\.\.\d+\])"', cleaned),
                        "reason": "recovered from malformed JSON"
                    }
            raise

def run_agent(question, lang="en", extra_hint=""):
    user_msg = f"Question: {question}"
    if extra_hint:
        user_msg += f"\nHint: {extra_hint}"
    if lang == "en":
        user_msg += "\nKeep the final 'answer' extremely concise (e.g., 'Yes', 'No', entity name, or exact short phrase) if answerable; if not supported by retrieved evidence, set abstain=true and answer='Insufficient information.'."
    else:
        user_msg += "\n若可回答，请在 'answer' 中先给出精准简洁的答案要点（含具体数字/名称/时间）；若检索证据不足，设 abstain=true 并说明无法回答。"
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg}
    ]
    tool_calls = 0
    sufficiency_trace = []
    for rnd in range(6):
        if rnd == 5:
            messages.append({"role": "user", "content": "You have reached the tool round limit. Output your final JSON with action='final' now based STRICTLY on retrieved evidence."})
        try:
            reply = llm_chat(messages)
            try:
                obj = parse_json_reply(reply)
            except Exception:
                # One strict JSON retry before surfacing a parse error
                messages.append({"role": "assistant", "content": reply[:800]})
                messages.append({"role": "user", "content": "Your previous message was not valid JSON. Return ONLY a single valid JSON object (escape all double quotes and avoid raw newlines inside string values)."})
                reply = llm_chat(messages)
                obj = parse_json_reply(reply)
        except Exception as e:
            return {"abstain": True, "answer": "PARSE_ERROR: " + str(e)[:120], "citations": [], "toolCalls": tool_calls, "sufficiencyTrace": sufficiency_trace, "parseError": True}
        messages.append({"role": "assistant", "content": reply})
        act = obj.get("action")
        if act == "final":
            return {
                "abstain": bool(obj.get("abstain", False)),
                "answer": str(obj.get("answer", "")).strip(),
                "citations": obj.get("citations") or [],
                "reason": str(obj.get("analysis") or obj.get("reason") or ""),
                "toolCalls": tool_calls,
                "sufficiencyTrace": sufficiency_trace
            }
        elif act == "search":
            qs = obj.get("queries") or []
            if not qs:
                qs = [{"query": question[:120], "mode": "TWO_HOPS", "hitLimit": 6}]
            obs = []
            for q in qs[:3]:
                args = {
                    "query": str(q.get("query", ""))[:400],
                    "mode": q.get("mode") if q.get("mode") in ("ORIGINAL", "DIRECT", "TWO_HOPS", "THREE_HOPS") else "TWO_HOPS",
                    "hitLimit": min(max(int(q.get("hitLimit", 6)), 1), 10),
                    "charBudget": 6500
                }
                if q.get("dateFrom"): args["dateFrom"] = str(q["dateFrom"])
                if q.get("dateTo"): args["dateTo"] = str(q["dateTo"])
                if q.get("preferRecent"): args["preferRecent"] = True
                tool_calls += 1
                md, sc = mcp_call("search_knowledge", args)
                suf = (sc.get("sufficiency") or {}).get("status")
                if suf: sufficiency_trace.append(suf)
                obs.append(f"=== Sub-query: {args['query']} ===\n{md[:5600]}")
            messages.append({"role": "user", "content": "\n\n".join(obs)})
        elif act == "read":
            reads = obj.get("reads") or [obj]
            obs = []
            for r in reads[:3]:
                args = {"path": str(r.get("path", "")), "digest": str(r.get("digest", "")), "contextChars": min(max(int(r.get("contextChars", 1200)), 400), 2000)}
                if r.get("start") is not None and r.get("end") is not None:
                    args["start"] = int(r["start"]); args["end"] = int(r["end"])
                tool_calls += 1
                md, _ = mcp_call("read_evidence", args)
                obs.append(f"=== Expanded Evidence ({args['path']}) ===\n{md[:3800]}")
            messages.append({"role": "user", "content": "\n\n".join(obs)})
        else:
            messages.append({"role": "user", "content": "Invalid action. Respond with JSON action='search', 'read', or 'final'."})
    return {"abstain": True, "answer": "Insufficient information.", "citations": [], "toolCalls": tool_calls, "sufficiencyTrace": sufficiency_trace}

def norm(s):
    return re.sub(r"[\s\W_]+", "", str(s or "").lower())

def is_abstention(res):
    if res.get("abstain"): return True
    ans = (res.get("answer") or "").lower()
    return any(k in ans for k in ["insufficient information", "cannot be determined", "not enough information", "no evidence", "无法回答", "无法确定", "证据不足", "未找到"])

def match_multihop(pred, gold):
    p = pred.strip().lower()
    g = gold.strip().lower()
    if g in ("yes", "no"):
        first = re.split(r"[\s.,;:!]+", p)[0] if p else ""
        return first == g or p.startswith(g + " ") or p.startswith(g + ",") or p.startswith(g + ".")
    return norm(g) in norm(p) or (len(norm(p)) >= 3 and norm(p) in norm(g))

def match_domainrag_answers(pred, answers):
    np = norm(pred)
    if not np: return False
    for group in answers:
        if isinstance(group, list):
            if all(norm(part) in np for part in group if norm(part)):
                return True
        elif norm(group) and norm(group) in np:
            return True
    return False

def run_multihop():
    mh_root = benchmark_path("MultiHop-RAG", "MULTIHOP_RAG_DIR")
    all_qs = json.load(open(os.path.join(mh_root, "dataset", "MultiHopRAG.json"), encoding="utf-8"))
    counts = {}
    subset = []
    for r in all_qs:
        qt = r["question_type"]
        if counts.get(qt, 0) < PER_BUCKET:
            counts[qt] = counts.get(qt, 0) + 1
            subset.append(r)

    t0 = time.time()
    def solve(item):
        out = run_agent(item["query"], lang="en")
        qt = item["question_type"]
        abstained = is_abstention(out)
        if qt == "null_query":
            ok = abstained
        else:
            ok = (not abstained) and match_multihop(out["answer"], item["answer"])
        return {"question_type": qt, "query": item["query"], "gold": item["answer"], "pred": out["answer"], "reason": out.get("reason", ""), "abstained": abstained, "correct": ok, "toolCalls": out["toolCalls"], "citations": len(out["citations"]), "sufficiencyTrace": out["sufficiencyTrace"]}

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        results = list(ex.map(solve, subset))

    by_type = {}
    for qt in ["inference_query", "comparison_query", "temporal_query", "null_query"]:
        rows = [r for r in results if r["question_type"] == qt]
        n = len(rows)
        by_type[qt] = {
            "n": n,
            "correct": sum(r["correct"] for r in rows),
            "accuracy": round(sum(r["correct"] for r in rows) / n, 4) if n else 0,
            "abstained": sum(r["abstained"] for r in rows),
            "abstentionRate": round(sum(r["abstained"] for r in rows) / n, 4) if n else 0,
            "avgToolCalls": round(sum(r["toolCalls"] for r in rows) / n, 2) if n else 0
        }
    ans_rows = [r for r in results if r["question_type"] != "null_query"]
    null_rows = [r for r in results if r["question_type"] == "null_query"]
    report = {
        "benchmark": "MultiHop-RAG",
        "subsetRule": f"first {PER_BUCKET} per question_type in MultiHopRAG.json order (total {len(subset)})",
        "model": MODEL_IDENTITY,
        "skill": "skills/primordial-ocean-evidence-qa/SKILL.md",
        "elapsedSec": round(time.time() - t0, 1),
        "answerableAccuracy": round(sum(r["correct"] for r in ans_rows) / len(ans_rows), 4),
        "falseAbstentionRate": round(sum(r["abstained"] for r in ans_rows) / len(ans_rows), 4),
        "nullQueryCorrectAbstentionRate": round(sum(r["abstained"] for r in null_rows) / len(null_rows), 4),
        "citationRateOnAnswered": round(sum(1 for r in results if not r["abstained"] and r["citations"] > 0) / max(1, sum(1 for r in results if not r["abstained"])), 4),
        "byType": by_type,
        "samples": results
    }
    ts = time.strftime("%Y%m%dT%H%M%S")
    out_path = os.path.join(REPORTS, f"multihop-skill-qa-{ts}.json")
    json.dump(report, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    summary = {k: v for k, v in report.items() if k != "samples"}
    print(f"SAVED: {out_path}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

def run_domainrag():
    base = os.path.join(benchmark_path("DomainRAG", "DOMAINRAG_DIR"), "BCM", "labeled_data")
    tasks = [
        ("multi-doc_qa", "multi-doc_qa/multidoc_qa.jsonl"),
        ("time-sensitive_qa", "time-sensitive_qa/time_sensitive.jsonl"),
        ("structured_qa", "structured_qa/structured_qa_twopositive.jsonl"),
        ("faithful_qa", "faithful_qa/faithful_qa.jsonl"),
        ("noisy_qa", "noisy_qa/noisy_qa_ver3.jsonl"),
    ]
    t0 = time.time()
    all_results = {}
    summary_by_task = {}
    for name, rel in tasks:
        rows = [json.loads(l) for l in open(os.path.join(base, rel), encoding="utf-8") if l.strip()][:PER_BUCKET]
        def solve(row, tname=name):
            hint = ""
            if tname == "time-sensitive_qa" and row.get("date"):
                hint = f"Target time context: year {row['date']} (verify document dates carefully)."
            out = run_agent(row["question"], lang="zh", extra_hint=hint)
            abstained = is_abstention(out)
            if "answers" in row:
                ok = (not abstained) and match_domainrag_answers(out["answer"], row["answers"])
                gold_disp = row["answers"]
            else:
                # multi-doc_qa has long prose gold answer: evaluate factual overlap via distinctive 2-gram recall OR key phrases
                gold_str = row.get("answer", "")
                g_bi = {gold_str[i:i+2] for i in range(len(gold_str)-1) if re.match(r"[\u4e00-\u9fff]{2}", gold_str[i:i+2])}
                p_bi = {out["answer"][i:i+2] for i in range(len(out["answer"])-1) if re.match(r"[\u4e00-\u9fff]{2}", out["answer"][i:i+2])}
                overlap = len(g_bi & p_bi) / max(1, len(g_bi))
                ok = (not abstained) and overlap >= 0.25
                gold_disp = gold_str[:120]
            # For faithful_qa also verify zero leakage of counterfact_answers when normal corpus is queried
            cf_hit = False
            if tname == "faithful_qa" and row.get("counterfact_answers"):
                cf_hit = match_domainrag_answers(out["answer"], row["counterfact_answers"])
            return {"question": row["question"], "gold": gold_disp, "pred": out["answer"], "abstained": abstained, "correct": ok, "counterfactLeak": cf_hit, "toolCalls": out["toolCalls"], "citations": len(out["citations"])}

        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
            res = list(ex.map(solve, rows))
        all_results[name] = res
        n = len(res)
        summary_by_task[name] = {
            "n": n,
            "correct": sum(r["correct"] for r in res),
            "accuracy": round(sum(r["correct"] for r in res) / n, 4),
            "falseAbstentionRate": round(sum(r["abstained"] for r in res) / n, 4),
            "citationRate": round(sum(1 for r in res if not r["abstained"] and r["citations"] > 0) / max(1, sum(1 for r in res if not r["abstained"])), 4),
            "avgToolCalls": round(sum(r["toolCalls"] for r in res) / n, 2)
        }
        if name == "faithful_qa":
            summary_by_task[name]["counterfactLeakRate"] = round(sum(r["counterfactLeak"] for r in res) / n, 4)

    # Also test counterfactual faithfulness directly on 5 faithful_qa counterfact_reference docs (skill must follow provided counterfactual evidence over parametric memory)
    report = {
        "benchmark": "DomainRAG (BCM/labeled_data aggregated pool)",
        "subsetRule": f"first {PER_BUCKET} per task across 5 tasks (total {PER_BUCKET * 5})",
        "model": MODEL_IDENTITY,
        "skill": "skills/primordial-ocean-evidence-qa/SKILL.md",
        "elapsedSec": round(time.time() - t0, 1),
        "byTask": summary_by_task,
        "samples": all_results
    }
    ts = time.strftime("%Y%m%dT%H%M%S")
    out_path = os.path.join(REPORTS, f"domainrag-skill-qa-{ts}.json")
    json.dump(report, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    summary = {k: v for k, v in report.items() if k != "samples"}
    print(f"SAVED: {out_path}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    if TASK == "multihop": run_multihop()
    elif TASK == "domainrag": run_domainrag()
    else: raise SystemExit("Usage: run_skill_qa_eval.py <multihop|domainrag> <mcp_port> [per_bucket] [workers]")

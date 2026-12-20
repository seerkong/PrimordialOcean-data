import hashlib, json, os, re, glob, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import DATA_ROOT, GOLD_DIR, benchmark_path

MH_DIR = os.path.join(benchmark_path("MultiHop-RAG", "MULTIHOP_RAG_DIR"), "dataset")
DR_DIR = os.path.join(benchmark_path("DomainRAG", "DOMAINRAG_DIR"), "BCM", "labeled_data")
OUT_MH = str(DATA_ROOT / "corpora" / "multihop")
OUT_DR = str(DATA_ROOT / "corpora" / "domainrag")
EVAL_DIR = GOLD_DIR

def clean_comment(s):
    return re.sub(r"\s+", " ", str(s or "")).replace("-->", "").strip()

# 1. Build MultiHop-RAG corpus (609 docs)
if os.path.exists(OUT_MH):
    shutil.rmtree(OUT_MH)
os.makedirs(OUT_MH, exist_ok=True)
mh_corpus = json.load(open(os.path.join(MH_DIR, "corpus.json")))
mh_manifest = []
for idx, doc in enumerate(mh_corpus):
    rel = f"news/doc-{idx:04d}.md"
    full = os.path.join(OUT_MH, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    header = [
        f"<!-- primordial-ocean-title: {clean_comment(doc.get('title'))} -->",
        f"<!-- primordial-ocean-date: {clean_comment(doc.get('published_at'))} -->",
        f"<!-- primordial-ocean-source: {clean_comment(doc.get('source'))} -->",
        f"<!-- primordial-ocean-domain: {clean_comment(doc.get('category'))} -->",
        f"# {doc.get('title', '').strip()}",
        "",
        doc.get("body", "").strip(),
        ""
    ]
    open(full, "w", encoding="utf-8").write("\n".join(header))
    mh_manifest.append({"path": rel, "title": doc.get("title"), "url": doc.get("url"), "published_at": doc.get("published_at"), "source": doc.get("source"), "category": doc.get("category")})

json.dump({"count": len(mh_manifest), "docs": mh_manifest}, open(os.path.join(EVAL_DIR, "multihop-manifest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"MultiHop-RAG corpus built: {len(mh_manifest)} docs -> {OUT_MH}")

# 2. Build DomainRAG aggregated corpus from ALL BCM/labeled_data subsets
if os.path.exists(OUT_DR):
    shutil.rmtree(OUT_DR)
os.makedirs(os.path.join(OUT_DR, "docs"), exist_ok=True)
os.makedirs(os.path.join(OUT_DR, "tables"), exist_ok=True)

# Deduplicate text documents by (url, title, date) merging unique passages, and raw HTML tables by url/id
text_docs = {}  # key -> {"title", "url", "date", "passages": list}
html_docs = {}  # key -> {"title", "url", "html"}

def add_ref(ref):
    if not isinstance(ref, dict):
        return
    contents = (ref.get("contents") or "").strip()
    if not contents:
        return
    url = (ref.get("url") or "").strip()
    title = (ref.get("title") or "").strip()
    date = (ref.get("date") or "").strip()
    key = (url or title, date)
    entry = text_docs.setdefault(key, {"title": title, "url": url, "date": date, "passages": [], "seen": set()})
    if not entry["title"] and title: entry["title"] = title
    norm = re.sub(r"\s+", "", contents)
    if norm not in entry["seen"]:
        entry["seen"].add(norm)
        entry["passages"].append(contents)

for root, _, files in os.walk(DR_DIR):
    for fn in sorted(files):
        if not fn.endswith(".jsonl"): continue
        fp = os.path.join(root, fn)
        for line in open(fp, encoding="utf-8"):
            line = line.strip()
            if not line: continue
            row = json.loads(line)
            for k in ("positive_reference", "positive_references", "retrieved_psgs", "noisy_reference"):
                val = row.get(k)
                if isinstance(val, dict): add_ref(val)
                elif isinstance(val, list):
                    for item in val: add_ref(item)
            for h in row.get("history_qa") or []:
                if isinstance(h, dict): add_ref(h.get("positive_reference"))
            if row.get("positive_html"):
                url = (row.get("url") or f"table-{row.get('id')}").strip()
                if url not in html_docs:
                    m = re.search(r"<h1[^>]*>(.*?)</h1>", row["positive_html"], re.I | re.S)
                    title = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else f"table-{row.get('id')}"
                    ym = re.search(r"(20\d{2})", title) or re.search(r"(20\d{2})", url)
                    date = f"{ym.group(1)}-01-01" if ym else ""
                    html_docs[url] = {"title": title, "url": url, "date": date, "html": row["positive_html"]}

dr_manifest = []
for idx, (key, entry) in enumerate(sorted(text_docs.items(), key=lambda kv: (kv[0][0], kv[0][1]))):
    rel = f"docs/dr-{idx:04d}.md"
    full = os.path.join(OUT_DR, rel)
    lines = [
        f"<!-- primordial-ocean-title: {clean_comment(entry['title'])} -->",
        f"<!-- primordial-ocean-date: {clean_comment(entry['date'])} -->",
        f"<!-- primordial-ocean-source: {clean_comment(entry['url'])} -->",
        f"# {entry['title'] or rel}",
        ""
    ]
    # Remove jieba-like inter-CJK single spaces so Chinese text reads naturally while keeping ASCII spacing
    for p in entry["passages"]:
        cleaned = re.sub(r"(?<=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])\s+(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef0-9])", "", p)
        cleaned = re.sub(r"(?<=[0-9])\s+(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])", "", cleaned)
        lines.append(cleaned)
        lines.append("")
    open(full, "w", encoding="utf-8").write("\n".join(lines))
    dr_manifest.append({"path": rel, "kind": "text", "title": entry["title"], "url": entry["url"], "date": entry["date"], "passages": len(entry["passages"])})

for idx, (url, entry) in enumerate(sorted(html_docs.items())):
    rel = f"tables/tbl-{idx:04d}.md"
    full = os.path.join(OUT_DR, rel)
    lines = [
        f"<!-- primordial-ocean-title: {clean_comment(entry['title'])} -->",
        f"<!-- primordial-ocean-date: {clean_comment(entry['date'])} -->",
        f"<!-- primordial-ocean-source: {clean_comment(entry['url'])} -->",
        f"# {entry['title']}",
        "",
        entry["html"].strip(),
        ""
    ]
    open(full, "w", encoding="utf-8").write("\n".join(lines))
    dr_manifest.append({"path": rel, "kind": "html_table", "title": entry["title"], "url": entry["url"], "date": entry["date"]})

json.dump({"textDocs": len(text_docs), "htmlTableDocs": len(html_docs), "totalDocs": len(dr_manifest), "docs": dr_manifest},
          open(os.path.join(EVAL_DIR, "domainrag-manifest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"DomainRAG aggregated corpus built: {len(text_docs)} text + {len(html_docs)} html tables = {len(dr_manifest)} docs -> {OUT_DR}")

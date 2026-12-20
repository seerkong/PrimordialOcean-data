#!/usr/bin/env python3
"""Lightweight local standard POST /v1/rerank HTTP server backed by fastembed ONNX cross-encoder."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from fastembed.rerank.cross_encoder import TextCrossEncoder

MODEL_NAME = sys.argv[2] if len(sys.argv) > 2 else "Xenova/ms-marco-MiniLM-L-6-v2"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18979

encoder = TextCrossEncoder(model_name=MODEL_NAME)
# Warmup ONNX session
list(encoder.rerank("warmup", ["warmup doc"]))
enc_lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/health":
            body = json.dumps({"status": "ok", "model": MODEL_NAME}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.path not in ("/v1/rerank", "/rerank", "/api/rerank"):
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        query = str(payload.get("query") or "")
        docs = payload.get("documents") or payload.get("texts") or []
        top_n = int(payload.get("top_n") or len(docs))
        if not query or not docs:
            out = {"model": MODEL_NAME, "results": []}
        else:
            # Cap per-doc length to ~900 chars for fast ONNX cross-encoder attention (<60ms for 30 docs)
            trimmed = [str(d)[:900] for d in docs]
            with enc_lock:
                scores = list(encoder.rerank(query, trimmed))
            ranked = sorted(
                [{"index": i, "relevance_score": float(s)} for i, s in enumerate(scores)],
                key=lambda x: x["relevance_score"],
                reverse=True,
            )[: max(1, min(top_n, len(docs)))]
            out = {"model": MODEL_NAME, "results": ranked}
        body = json.dumps(out).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"Local /v1/rerank ready on http://127.0.0.1:{PORT} (model={MODEL_NAME})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()

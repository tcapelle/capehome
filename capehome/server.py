import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import db
from .config import ROOT, config

STATUSES = {"new", "shortlist", "visit", "rejected"}
busy = threading.Lock()


def run_refresh():
    from .cli import refresh
    try:
        refresh()
    finally:
        busy.release()


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def local(self):  # refuse requests other websites could trigger
        return re.fullmatch(r"(localhost|127\.0\.0\.1)(:\d+)?", self.headers.get("Host", ""))

    def do_GET(self):
        if not self.local():
            return self.reply(403, {"error": "local only"})
        if self.path == "/":
            return self.reply(200, (ROOT / "web" / "index.html").read_bytes(), "text/html")
        if self.path == "/api/houses":
            cfg, c = config(), db.connect()
            runs = [dict(r) for r in c.execute("SELECT source, at, ok, found, error FROM runs r WHERE rowid=(SELECT max(rowid) FROM runs WHERE source=r.source)") if r["source"] not in cfg.get("refused", [])]
            return self.reply(200, {"houses": db.houses(c, cfg), "runs": runs, "config": {k: cfg[k] for k in ("town", "centre", "budget", "weights")}, "quartiers": list(cfg["places"]["quartiers"]), "refreshing": busy.locked()})
        m = re.fullmatch(r"/api/house/(\d+)/history", self.path)
        if m:
            return self.reply(200, {"ads": db.timeline(db.connect(), int(m[1]))})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        if not self.local() or self.headers.get("Content-Type") != "application/json":
            return self.reply(403, {"error": "local only"})
        body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 100_000)) or b"{}")
        if self.path == "/api/refresh":
            if not busy.acquire(blocking=False):
                return self.reply(409, {"error": "already refreshing"})
            threading.Thread(target=run_refresh, daemon=True).start()
            return self.reply(202, {"ok": True})
        m = re.fullmatch(r"/api/house/(\d+)", self.path)
        if not m or ("status" in body and body["status"] not in STATUSES):
            return self.reply(400, {"error": "bad request"})
        c = db.connect()
        if not c.execute("SELECT 1 FROM houses WHERE id=?", (int(m[1]),)).fetchone():
            return self.reply(404, {"error": "no such house"})
        db.choose(c, int(m[1]), **{k: str(body[k])[:5000] for k in ("status", "notes") if k in body})
        self.reply(200, {"ok": True})

    def log_message(self, *a):
        pass


def serve(port):
    print(f"Capehome dashboard: http://localhost:{port}", flush=True)
    if not db.connect().execute("SELECT 1 FROM listings LIMIT 1").fetchone() and busy.acquire(blocking=False):
        print("Empty database: reading the portals now (a few minutes), the page fills in as they come.", flush=True)
        threading.Thread(target=run_refresh, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

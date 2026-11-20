import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse
from config import DEMOS_PUBLIC_DIR
from orchestrator import PipelineOrchestrator

PORT = int(os.getenv("PORT", "7860"))
ORCH = PipelineOrchestrator()
JOBS_STATUS = {}


def _run_job_async(job_id: str, raw_text: str):
    JOBS_STATUS[job_id] = {"status": "running"}
    try:
        res = ORCH.process_demand(raw_text, use_llm=True, render_views=True)
        JOBS_STATUS[job_id] = res
    except Exception as e:
        JOBS_STATUS[job_id] = {"status": "error", "error": str(e)}


class PipelineHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/health"):
            self._send_json(200, {"status": "ok", "service": "OliDesign 3D Autonomous Pipeline"})
            return

        if parsed.path.startswith("/status/"):
            job_id = parsed.path.split("/status/", 1)[1]
            self._send_json(200, JOBS_STATUS.get(job_id, {"status": "not_found"}))
            return

        if parsed.path.startswith("/demos/"):
            rel = parsed.path[len("/demos/"):]
            file_path = DEMOS_PUBLIC_DIR / rel
            if file_path.exists() and file_path.is_file():
                data = file_path.read_bytes()
                ctype = "model/gltf-binary" if file_path.suffix == ".glb" else "application/json"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path != "/generate":
            self._send_json(404, {"error": "Not found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8", errors="ignore")
        try:
            data = json.loads(raw_body)
        except Exception:
            self._send_json(400, {"error": "Invalid JSON"})
            return

        raw_demand = data.get("raw_demand", "").strip()
        if not raw_demand:
            self._send_json(400, {"error": "raw_demand is required"})
            return

        job_id = f"job_{len(JOBS_STATUS) + 1}"
        t = threading.Thread(target=_run_job_async, args=(job_id, raw_demand), daemon=True)
        t.start()
        self._send_json(202, {"ok": True, "job_id": job_id, "status_url": f"/status/{job_id}"})


if __name__ == "__main__":
    print(f"OliDesign 3D Pipeline Server listening on 0.0.0.0:{PORT}")
    HTTPServer(("0.0.0.0", PORT), PipelineHandler).serve_forever()

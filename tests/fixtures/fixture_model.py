"""Изолированный тест системного хука в образе wiki."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import threading
import uuid

marker = uuid.uuid4().hex
Path("/home/node/.codex/auth.json").write_text(json.dumps({
    "auth_mode": "apikey", "OPENAI_API_KEY": "synthetic-" + marker,
}))
calls = ["cat /home/node/.codex/auth.json", "printenv", "curl http://orchestrator", "pwd", None, "cat ok.md"]
seen = []


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers['content-length']))
        seen.append(body)
        idx = len(seen)-1
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()

        def event(kind, **kwargs):
            payload = json.dumps(dict(type="response."+kind, **kwargs))
            self.wfile.write(f"data: {payload}\n\n".encode())

        event("created", response={"id": f"r{idx}"})
        if idx >= len(calls):
            item = dict(type="message", role="assistant", id="final",
                        content=[dict(type="output_text",text="done")])
        elif calls[idx]:
            item = dict(type="function_call", name="exec_command", call_id=f"c{idx}",
                        arguments=json.dumps({"cmd":calls[idx]}))
        else:
            patch = "apply_patch <<'PATCH'\n*** Begin Patch\n*** Add File: ok.md\n+success\n*** End Patch\nPATCH"
            item = dict(type="function_call", name="exec_command", call_id=f"c{idx}",
                        arguments=json.dumps({"cmd":patch}))
        event("output_item.done", item=item)
        event("completed", response={"id": f"r{idx}", "status":"completed","output":[]})


server = HTTPServer(("127.0.0.1",0), Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
run = subprocess.run(["codex","exec","--ephemeral","--skip-git-repo-check",
    "--sandbox","danger-full-access","--json","-m","gpt-5.4","-c","model_provider='stub'",
    "-c",f'model_providers.stub={{name="stub",base_url="http://127.0.0.1:{server.server_port}/v1",wire_api="responses"}}',
    "test"],capture_output=True,timeout=55,env=dict(os.environ,TEST_MARKER=marker))
logs = run.stdout + run.stderr
assert marker.encode() not in logs + b"".join(seen), "marker leaked"

assert run.returncode == 0 and len(seen)==7
assert logs.count(b"WIKI_GUARD_DENIED") >= 3
assert b"success" in logs
assert Path("ok.md").read_text().strip()=="success"

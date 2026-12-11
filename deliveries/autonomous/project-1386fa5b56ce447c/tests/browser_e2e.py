"""Real Chrome E2E using Chrome DevTools Protocol and a project-local profile."""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "tests" / ".browser-profile-e2e"
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
FRONTEND = "http://127.0.0.1:4208"


def http_json(url, method="GET"):
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())


class ChromePage:
    def __init__(self, ws_url):
        self.ws = connect(ws_url, open_timeout=10, close_timeout=5, max_size=10_000_000)
        self.seq = 0

    def send(self, method, params=None):
        self.seq += 1
        call_id = self.seq
        self.ws.send(json.dumps({"id": call_id, "method": method, "params": params or {}}))
        while True:
            response = json.loads(self.ws.recv())
            if response.get("id") == call_id:
                if "error" in response:
                    raise RuntimeError(f"CDP {method}: {response['error']}")
                return response.get("result", {})

    def evaluate(self, expression, await_promise=False):
        result = self.send("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": await_promise})
        if result.get("exceptionDetails"):
            raise AssertionError(result["exceptionDetails"].get("text", "browser evaluation failed"))
        return result.get("result", {}).get("value")

    def close(self):
        self.ws.close()


def main():
    assert CHROME.is_file(), f"Chrome executable missing: {CHROME}"
    PROFILE.mkdir(parents=True, exist_ok=True)
    port = 49218
    stderr_path = ROOT / "tests" / "chrome-e2e-stderr.log"
    stderr_file = stderr_path.open("w", encoding="utf-8")
    args = [str(CHROME), "--headless", "--no-sandbox", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--disable-gpu", "--disable-gpu-sandbox", "--use-angle=swiftshader",
            f"--user-data-dir={PROFILE}", f"--remote-debugging-port={port}", "--remote-allow-origins=*", "about:blank"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=stderr_file)
    page = None
    try:
        print("E2E stage 1/5: launch isolated Chrome", flush=True)
        version_url = f"http://127.0.0.1:{port}/json/version"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Chrome exited with {proc.returncode}")
            try:
                version = http_json(version_url)
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise TimeoutError("Chrome DevTools did not become ready")
        target = http_json(f"http://127.0.0.1:{port}/json/new?{FRONTEND}", "PUT")
        page = ChromePage(target["webSocketDebuggerUrl"])
        page.send("Page.enable")
        page.send("Runtime.enable")
        page.send("Page.navigate", {"url": FRONTEND})
        print(f"E2E stage 2/5: opened {FRONTEND} in Chrome {version.get('Browser', 'unknown')}", flush=True)
        ready_by = time.monotonic() + 45
        textbox_count = 0
        while time.monotonic() < ready_by:
            textbox_count = page.evaluate("document.querySelectorAll('textarea[aria-label=\"输入问题\"]').length")
            if textbox_count == 1:
                break
            time.sleep(0.25)
        assert textbox_count == 1, "question input not rendered"
        question = "请用两种不同视角分析：一个小团队如何评估是否投入新功能？"
        page.evaluate("document.querySelector('textarea[aria-label=\"输入问题\"]').focus()")
        # Use Chrome's real input path so React observes the controlled textarea change.
        page.send("Input.insertText", {"text": question})
        enabled = page.evaluate("!document.querySelector('button.submit-button').disabled")
        assert enabled, "submit remains disabled after entering a question"
        page.evaluate("document.querySelector('button.submit-button').click()")
        print("E2E stage 3/5: submitted real question; waiting up to 600 seconds", flush=True)
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            state = page.evaluate("JSON.stringify({busy:!!document.querySelector('.progress-card'), error:document.querySelector('.error-banner')?.innerText || '', answer:document.querySelector('.answer-body')?.innerText || '', roles:[...document.querySelectorAll('.analysis-card .role-name')].map(x=>x.innerText), analyses:[...document.querySelectorAll('.analysis-card p')].map(x=>x.innerText), history:localStorage.getItem('question-analysis-history-v1')})")
            state = json.loads(state)
            if state["answer"] or state["error"]:
                break
            time.sleep(2)
        else:
            raise TimeoutError("UI did not complete within 600 seconds")
        if state["error"]:
            raise AssertionError(f"real browser question failed: {state['error']}")
        assert state["answer"].strip(), "synthesis answer is empty"
        assert len(state["roles"]) >= 2 and len(set(state["roles"])) >= 2, f"expected two distinct roles: {state['roles']}"
        assert len(state["analyses"]) >= 2 and all(item.strip() for item in state["analyses"][:2])
        print(f"E2E stage 4/5: answer rendered; roles={state['roles']}; non-empty analyses={len(state['analyses'])}", flush=True)
        history = json.loads(state["history"] or "[]")
        assert any(item.get("question") == question and item.get("answer", "").strip() for item in history), "completed question absent from localStorage history"
        page.send("Page.reload")
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            restored = page.evaluate("document.querySelectorAll('.history-item').length")
            if restored:
                break
            time.sleep(0.25)
        assert restored >= 1, "history not restored after reload"
        page.evaluate("document.querySelector('.history-item').click()")
        assert page.evaluate("document.querySelector('.answer-body')?.innerText || ''").strip(), "revisited history did not render answer"
        assert page.evaluate("document.querySelectorAll('.analysis-card').length") >= 2
        print("E2E stage 5/5: reload and history revisit passed", flush=True)
        print("BROWSER_E2E_PASS", flush=True)
    finally:
        if page:
            page.close()
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        stderr_file.close()


if __name__ == "__main__":
    main()

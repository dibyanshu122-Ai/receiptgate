"""Optional headless-browser smoke test; Playwright isn't a runtime dependency.

Run with an installed Chromium and playwright: python tests/ui_smoke.py
"""
import os
import sys
import json
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from receiptgate.server import Handler
from playwright.sync_api import sync_playwright

with ThreadingHTTPServer(("127.0.0.1",0), Handler) as app:
    t = Thread(target=app.serve_forever, daemon=True)
    t.start()
    try:
        with sync_playwright() as p:
            kwargs={"headless":True, "args":["--no-sandbox"]}
            if os.environ.get("CHROMIUM_PATH"):
                kwargs["executable_path"] = os.environ["CHROMIUM_PATH"]
            b = p.chromium.launch(**kwargs)
            page = b.new_page(viewport={"width":1440,"height":1000})
            errors=[]
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{app.server_port}/")
            page.locator("#verdict").wait_for()
            page.wait_for_function("document.querySelector('#verdict').textContent.includes('VERIFIED')")
            assert page.locator("#reason-code").inner_text()=="VERIFIED"
            assert page.locator("#case-number").inner_text()=="152"
            Path(ROOT/"benchmarks"/"ui-screenshots").mkdir(exist_ok=True)
            page.screenshot(path=str(ROOT/"benchmarks"/"ui-screenshots"/"confirmed.png"),full_page=True)
            for key, text, code in [
                ("accepted_only","HOLD","NOT_CONFIRMED"),
                ("wrong_target","BLOCKED","RECEIPT_MISMATCH"),
                ("stale_state","HOLD","STATE_STALE"),
                ("unknown","HOLD","MISSING_STATE"),
                ("replay","BLOCKED","RECEIPT_REPLAY"),
                ("reversed","BLOCKED","STATE_OUTCOME_CHANGED"),
            ]:
                page.locator(f'button[data-key="{key}"]').click()
                page.locator("#run").click()
                page.wait_for_function("(code)=>document.querySelector('#reason-code').textContent === code", arg=code)
                assert text in page.locator("#verdict").inner_text()
                assert page.locator("#checks li").count()>0
                if key in ("accepted_only","unknown","replay"):
                    page.screenshot(path=str(ROOT/"benchmarks"/"ui-screenshots"/(key+".png")),full_page=True)
                print(f"PASS {key}: {code}")
            # Change source evidence, verify that the UI actually runs the engine.
            page.locator('button[data-key="confirmed"]').click()
            page.locator(".editor summary").click()
            snapshot=json.loads(page.locator("#json").input_value())
            snapshot["state"]["authority"]="not-the-provider"
            page.locator("#json").fill(json.dumps(snapshot))
            page.locator("#run").click()
            page.wait_for_function("document.querySelector('#reason-code').textContent === 'UNTRUSTED_STATE'")
            print("PASS edited snapshot")
            assert not errors, errors
            b.close()
            print("UI smoke test passed (7 presets, edited JSON, and displayed benchmark).")
    finally:
        app.shutdown();t.join(2)

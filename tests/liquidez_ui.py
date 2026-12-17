"""Ejecutar con Playwright en CI. El servidor solo expone una copia temporal."""
import json
import shutil
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from test_liquidez import ROOT, NOW, fixture, panel


def test_view(page, url, width):
    page.set_viewport_size({"width": width, "height": 930})
    page.goto(url, wait_until="networkidle")
    page.locator(".reading strong").wait_for(timeout=5000)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert page.locator(".driver").count() == 11
    assert page.locator(".bond").count() == 24
    assert page.locator("#curvas tbody tr").count() == 5
    assert page.locator("#curvas polyline").count() == 3
    assert page.locator("#agenda .scroll").first.evaluate("(node)=>node.scrollWidth <= node.clientWidth")
    if width in (390, 1410):
        page.screenshot(path=f"ui/prueba-{width}.png", full_page=True)
    for label in ("Z", "Índices", "Liquidez", "1M", "3M", "6M", "1A"):
        page.get_by_role("button", name=label, exact=True).click(timeout=4000)
        assert page.get_by_role("button", name=label, exact=True).get_attribute("aria-pressed") == "true"
    page.locator("#rsi").focus()
    page.keyboard.press("ArrowLeft")
    assert page.locator("#precio output").is_visible()
    assert page.locator("#rsi output").is_visible()
    assert page.locator("#precio output").inner_text().split(" · ")[0] == (
        page.locator("#rsi output").inner_text().split(" · ")[0])
    print("Interacción y ancho verificados", width)


def check():
    Path("ui").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        base = Path(tmp)
        for name in ("config", "data", "docs"):
            shutil.copytree(ROOT/name, base/name)
        with patch.object(panel, "load_one", side_effect=fixture):
            panel.run(base, NOW, offline=True)
        server = ThreadingHTTPServer(("127.0.0.1", 0),
                                     partial(SimpleHTTPRequestHandler, directory=str(base/"docs")))
        Thread(target=server.serve_forever, daemon=True).start()
        browser = p.chromium.launch(executable_path=shutil.which("google-chrome"))
        page = browser.new_page(reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        url = f"http://127.0.0.1:{server.server_port}/liquidez/"
        try:
            for width in (1410, 390, 320, 768, 1024):
                test_view(page, url, width)
            status = base/"docs/data/estado.json"
            data = json.loads(status.read_text())
            data["modules"]["liquidez"].update(available=False, stale=True, issues=["VIXCLS"])
            status.write_text(json.dumps(data))
            page.reload(wait_until="networkidle")
            assert "VIXCLS" in page.locator("#gauge").inner_text()
            assert page.locator("#rsi").is_visible()
            assert not errors, errors
        finally:
            print(errors)
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    check()

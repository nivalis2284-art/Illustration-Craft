"""Offline Studio smoke test with a synthetic project and disposable output."""

from pathlib import Path
import sys
import tempfile
import threading
import json
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio.server import Canvas, Library, Handler, ThreadingHTTPServer


def exercise(page, lib):
    failures = []
    page.on("pageerror", lambda error: failures.append(str(error)))
    page.set_default_timeout(15000)
    page.goto(lib.url)

    def click(selector):
        page.locator(selector).first.click()

    def wait():
        page.wait_for_selector("#stage:visible")
        page.wait_for_selector("#busy", state="hidden")

    def exported():
        page.wait_for_selector("a.link")
        click("#close")

    wait()
    click("#zoom")
    assert page.inner_text("#zoom") == "100%"
    click("#fit")
    click('[data-id="line"] span')
    click("#solo")
    click("#solo")
    click('button[data-mode="split"]')
    wait()
    assert page.locator("#divider").is_visible()
    click('button[data-mode="view"]')
    click("#flip")
    click('button[data-mode="note"]')
    b = page.locator("#stage").bounding_box()
    page.mouse.move(b["x"] + b["width"] * 0.25, b["y"] + b["height"] * 0.35)
    page.mouse.down()
    page.mouse.move(b["x"] + b["width"] * 0.45, b["y"] + b["height"] * 0.55, steps=10)
    page.mouse.up()
    page.fill("#memo", "保留笔压")
    click("#protect")
    click("#go")
    click("#feedback")
    exported()
    feedback = json.loads(next(lib.exports.rglob("*.json")).read_text("utf8"))
    note = feedback["annotations"][0]
    assert (
        note["layer"] == "line" and note["protect"] and abs(note["region"][0] - 352) < 2
    )
    click("#save")
    page.select_option("#saveMode", "copy")
    page.fill("#copy", "Copy")
    click("#go")
    page.wait_for_selector("#modal", state="hidden")
    wait()
    click("#export")
    page.fill("#width", "320")
    click(".batch")
    click("#go")
    exported()
    images = list(lib.exports.rglob("*.png"))
    assert len(images) == 2
    for file in images:
        with Image.open(file) as im:
            assert im.size == (320, 240)
    click("#export")
    page.select_option("#format", "zip")
    click("#go")
    exported()
    with page.expect_response("**/api/import") as response:
        page.set_input_files("#upload", next(lib.exports.rglob("*.zip")))
    assert response.value.ok
    page.wait_for_selector("#modal", state="hidden")
    wait()
    assert page.inner_text("#nCount") == "1"
    assert not failures, failures


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        doc = Canvas(640, 480)
        doc.layer("纸张", id="paper").fill("M0 0H640V480H0Z", "#f5e7d1")
        doc.layer("墨迹", id="line").stroke(
            "M80 330Q170 5 595 330", "#204b55", 25, pressure=[0, 1, 0.2]
        )
        doc.data["presets"] = [
            dict(name="单独墨迹", states={"paper": [False, 1], "line": [True, 1]})
        ]
        doc.save(Path(tmp) / "Studio")
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.lib = Library(tmp)
            server.lib.url = f"http://127.0.0.1:{server.server_port}/"
            br = p.chromium.launch()
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                exercise(
                    br.new_page(viewport={"width": 1440, "height": 900}), server.lib
                )
            finally:
                br.close()
                server.shutdown()
    print("Studio smoke test passed")


if __name__ == "__main__":
    main()

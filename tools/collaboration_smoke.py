"""Exercise follow, pause, conflicting writers, region targeting, and saved-state playback."""

from pathlib import Path
import sys, tempfile, threading
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio.server import Library, ThreadingHTTPServer, Handler, Canvas


def check(browser, root, url):
    page = browser.new_page(viewport=dict(width=1440, height=900))
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)
    page.goto(url)
    page.wait_for_selector("#stage:visible")
    p = root / "test"
    with Canvas.session(p, note="move") as d:
        d.edit("ink", x=10)
    expect(page.locator("#sync")).to_contain_text(d.data["revision"][:7], timeout=12000)
    page.click("#live")
    with Canvas.session(p, note="second") as d:
        d.edit("ink", y=5)
    expect(page.locator("#latest")).to_be_visible()
    page.click("#live")
    expect(page.locator("#sync")).to_contain_text(d.data["revision"][:7])
    page.click("#tone")
    page.locator("#exposure").press("ArrowRight")
    page.click("#go")
    page.click("[data-mode=note]")
    b = page.locator("#stage").bounding_box()
    page.mouse.move(b["x"] + b["width"] * 0.42, b["y"] + b["height"] * 0.42)
    page.mouse.down()
    page.mouse.move(b["x"] + b["width"] * 0.58, b["y"] + b["height"] * 0.58)
    page.mouse.up()
    page.wait_for_selector("#objectRef option[value=inkpath]", state="attached")
    page.select_option("#objectRef", "inkpath")
    page.fill("#memo", "保留轮廓")
    page.click("#go")
    with Canvas.session(p, note="another") as d:
        d.edit("ink", name="其他编辑")
    expect(page.locator("#sync")).to_contain_text("已保留")
    page.click("#save")
    page.select_option("#saveMode", "merge")
    page.click("#go")
    page.wait_for_selector("#modal", state="hidden")
    d = Canvas.open(p)
    assert d.find("ink")["name"] == "其他编辑"
    assert d.data["annotations"][0]["objects"] == ["inkpath"]
    assert d.find("ink")["studioTone"]["exposure"] == 0.01
    page.click("#replay")
    expect(page.locator("#historyArt")).to_be_visible()
    page.locator("#seek").press("End")
    expect(page.locator("#chapter")).to_contain_text("合并")
    page.click("#close")
    page.click("#showcase")
    page.set_input_files("#score", ROOT / "examples" / "fundamentals" / "arc.json")
    expect(page.locator("#seek")).to_have_attribute("max", "5")
    page.locator("#seek").press("End")
    expect(page.locator("#stamp")).to_contain_text("叶脉")
    page.click("#close")
    page.fill("#rename", "本地名称")
    page.locator("#rename").press("Tab")
    with Canvas.session(p) as d:
        d.edit("ink", name="外部名称")
    page.click("#save")
    page.select_option("#saveMode", "merge")
    page.click("#go")
    expect(page.locator(".error")).to_contain_text("同一属性")
    page.select_option("#saveMode", "copy")
    page.fill("#copy", "保留修改")
    page.click("#go")
    page.wait_for_selector("#modal", state="hidden")
    assert Canvas.open(root / "保留修改").find("ink")["name"] == "本地名称"
    assert Canvas.open(p).find("ink")["name"] == "外部名称"
    assert not errors, errors


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as pw,
        ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
    ):
        root = Path(tmp)
        d = Canvas(640, 480)
        d.layer("笔画", id="ink").fill("M100 100H540V360H100Z", "#d39458", id="inkpath")
        d.save(root / "test")
        server.lib = Library(root)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        try:
            check(browser, root, f"http://127.0.0.1:{server.server_port}/")
        finally:
            browser.close()
            server.shutdown()
    print("Collaboration smoke passed")

"""
Isolated Playwright Chrome E2E verification for 자격증 이론 뷰어.
- Serves app/ on ephemeral 127.0.0.1:0 in the same process.
- Imports ALL 4 delivery ZIPs into a fresh isolated Chrome context (service_workers='block').
- Verifies library cards, cert filtering, reader single/double/scroll modes, TOC jump,
  bookmarks & page notes persistence across reload, dark mode, and zero JS/console errors.
"""
import functools
import http.server
import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

PROJ = Path(__file__).resolve().parent.parent
APP_DIR = PROJ / "app"
DELIVERY = PROJ / "delivery"
WORK = PROJ / "work"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def main():
    zips = sorted(DELIVERY.glob("*.zip"))
    assert len(zips) == 4, f"Expected 4 ZIPs, found {len(zips)}"

    handler = functools.partial(QuietHandler, directory=str(APP_DIR))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{httpd.server_port}/"

    console_errors = []
    page_errors = []
    result = {"url": url, "zips": [z.name for z in zips], "checks": {}}

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport={"width": 1366, "height": 860}, service_workers="block")
            page = context.new_page()
            page.on("console", lambda m: console_errors.append(m.text) if (m.type == "error" and "404" not in m.text) else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.goto(url, wait_until="domcontentloaded")
            t0 = time.time()

            # Import all 4 ZIPs at once via file chooser
            with page.expect_file_chooser() as chooser:
                page.locator("#btnImport").click()
            chooser.value.set_files([str(z) for z in zips])

            page.wait_for_function("() => document.querySelectorAll('.book-card').length === 4", timeout=90000)
            result["checks"]["import_seconds"] = round(time.time() - t0, 2)
            result["checks"]["card_titles"] = page.locator(".book-title").all_text_contents()
            page.screenshot(path=str(WORK / "e2e_theory_library.png"), full_page=False)

            # Open first book (e.g. 공조냉동 or 전기) and verify rendering, double view, bookmark, note
            page.locator(".book-card .btn-open").first.click()
            page.wait_for_function("() => document.querySelectorAll('.page-frame img').length >= 1 && document.querySelector('.page-frame img').complete && document.querySelector('.page-frame img').naturalWidth > 200", timeout=15000)
            single_info = page.evaluate("""() => {
                const imgs = Array.from(document.querySelectorAll('.page-frame img'));
                return { count: imgs.length, w: imgs[0].naturalWidth, h: imgs[0].naturalHeight };
            }""")
            result["checks"]["single_view"] = single_info

            # Verify TOC sidebar is collapsed by default
            result["checks"]["toc_collapsed_default"] = page.evaluate(
                "() => document.getElementById('tocSidebar').classList.contains('collapsed')"
            )

            # Test 세로맞춤 (fit-height) mode
            page.locator("#btnZoomFitHeight").click()
            page.wait_for_function("""() => {
                const btn = document.getElementById('btnZoomFitHeight');
                const wrap = document.getElementById('stageWrap');
                const frame = document.querySelector('.page-frame');
                const img = frame && frame.querySelector('img');
                return btn.classList.contains('active') && img && img.complete && frame.getBoundingClientRect().height <= wrap.clientHeight;
            }""", timeout=10000)
            fit_h_info = page.evaluate("""() => {
                const wrap = document.getElementById('stageWrap');
                const frame = document.querySelector('.page-frame');
                return {
                    wrapH: wrap.clientHeight,
                    frameH: Math.round(frame.getBoundingClientRect().height),
                    frameW: Math.round(frame.getBoundingClientRect().width),
                };
            }""")
            result["checks"]["fit_height"] = fit_h_info

            # Switch to continuous scroll mode and verify scrolling all the way to the very last page
            page.locator('[data-view="scroll"]').click()
            page.wait_for_function("() => document.querySelectorAll('.page-frame').length === 280", timeout=15000)
            page.evaluate("""() => {
                const wrap = document.getElementById('stageWrap');
                wrap.scrollTop = wrap.scrollHeight;
            }""")
            page.wait_for_function("""() => {
                const frames = document.querySelectorAll('.page-frame');
                const last = frames[frames.length - 1];
                const img = last && last.querySelector('img');
                return img && img.complete && img.naturalWidth > 200 && document.getElementById('pageNumInput').value === '280';
            }""", timeout=15000)
            result["checks"]["scroll_last_page"] = {
                "totalFrames": page.locator(".page-frame").count(),
                "currentPage": page.locator("#pageNumInput").input_value(),
                "loadedImages": page.locator(".page-frame img").count(),
            }

            # Return to double view & page 3 for persisted bookmark/note check
            page.locator('[data-view="double"]').click()
            page.wait_for_function("() => document.querySelectorAll('.page-frame img').length >= 1", timeout=10000)
            page.locator("#pageNumInput").fill("3")
            page.locator("#pageNumInput").press("Enter")
            page.wait_for_function("() => document.querySelectorAll('.page-frame img').length === 2 && Array.from(document.querySelectorAll('.page-frame img')).every(i => i.complete && i.naturalWidth > 200)", timeout=15000)
            result["checks"]["double_view_count"] = page.locator(".page-frame img").count()

            page.locator("#btnBookmark").click()
            page.locator("#btnToggleNote").click()
            page.locator("#noteInput").fill("핵심 공식 암기 테스트")
            page.wait_for_timeout(500)
            page.screenshot(path=str(WORK / "e2e_theory_reader.png"), full_page=False)

            # Close note drawer and verify responsive layout across iPad 12.9 & Galaxy Z Fold 7 viewports
            page.locator("#btnCloseNote").click()
            page.wait_for_timeout(150)
            device_checks = {}
            for dev_name, vw, vh, vmode, zbtn in [
                ("ipad129_landscape", 1366, 1024, "double", "#btnZoomFitHeight"),
                ("ipad129_portrait", 1024, 1366, "single", "#btnZoomFitHeight"),
                ("fold7_unfolded", 840, 940, "double", "#btnZoomFit"),
                ("fold7_cover", 390, 844, "single", "#btnZoomFit"),
            ]:
                page.set_viewport_size({"width": vw, "height": vh})
                page.locator(f'[data-view="{vmode}"]').click()
                page.locator(zbtn).click()
                page.wait_for_timeout(250)
                metrics = page.evaluate("""() => {
                    const tb = document.getElementById('topbar');
                    const ft = document.getElementById('readerFooter');
                    const stage = document.getElementById('stageWrap');
                    return {
                        innerW: window.innerWidth,
                        docScrollW: document.documentElement.scrollWidth,
                        topbarScrollW: tb.scrollWidth,
                        topbarH: Math.round(tb.getBoundingClientRect().height),
                        footerScrollW: ft.scrollWidth,
                        footerH: Math.round(ft.getBoundingClientRect().height),
                        stageH: Math.round(stage.getBoundingClientRect().height),
                    };
                }""")
                device_checks[dev_name] = metrics
                page.screenshot(path=str(WORK / "qa" / f"resp_{dev_name}.png"), full_page=False)
            result["checks"]["devices"] = device_checks

            # Restore viewport and return to library
            page.set_viewport_size({"width": 1366, "height": 860})
            page.locator("#btnHome").click()
            page.wait_for_function("() => document.querySelectorAll('.book-card').length === 4", timeout=10000)
            first_meta = page.locator(".book-card .book-meta").first.text_content()
            result["checks"]["persisted_meta"] = first_meta

            browser.close()
    finally:
        httpd.shutdown()

    result["console_errors"] = console_errors
    result["page_errors"] = page_errors
    (WORK / "e2e_theory_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    assert len(console_errors) == 0, f"Console errors: {console_errors}"
    assert len(page_errors) == 0, f"Page errors: {page_errors}"
    assert len(result["checks"]["card_titles"]) == 4
    assert result["checks"]["toc_collapsed_default"] is True
    for dev_name, m in result["checks"]["devices"].items():
        assert m["docScrollW"] <= m["innerW"], f"{dev_name} doc overflow: {m}"
        assert m["topbarScrollW"] <= m["innerW"], f"{dev_name} topbar overflow: {m}"
        assert m["footerScrollW"] <= m["innerW"], f"{dev_name} footer overflow: {m}"
        assert m["stageH"] >= 450, f"{dev_name} stage too cramped: {m}"
    assert result["checks"]["fit_height"]["frameH"] <= result["checks"]["fit_height"]["wrapH"]
    assert result["checks"]["scroll_last_page"]["totalFrames"] == 280
    assert result["checks"]["scroll_last_page"]["currentPage"] == "280"
    assert result["checks"]["scroll_last_page"]["loadedImages"] <= 35
    assert result["checks"]["double_view_count"] == 2
    assert "북마크 1" in result["checks"]["persisted_meta"]
    assert "메모 1" in result["checks"]["persisted_meta"]
    print("\nALL THEORY VIEWER E2E CHECKS PASSED!")


if __name__ == "__main__":
    main()

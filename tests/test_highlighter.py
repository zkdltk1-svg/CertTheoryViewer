"""Run with python tests/test_highlighter.py and Playwright Chromium."""
import functools
import shutil
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def test_highlighter():
    app = Path(__file__).resolve().parents[1] / "app"
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(app))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 820, "height": 1080}, has_touch=True)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.wait_for_function("!!db")
        book = dict(id="demo", title="교재", pages=[
            dict(file=str(i), w=800, h=1000) for i in range(3)])
        page.evaluate("""async book => {
            const tx = db.transaction('pages','readwrite');
            const blob = new Blob(['<svg xmlns="http://www.w3.org/2000/svg" width="800" height="1000"/>'],
                                  {type:'image/svg+xml'});
            for (const pg of book.pages) tx.objectStore('pages').put(blob, 'demo/' + pg.file);
            await txDone(tx);
            await openBook(book);
        }""", book)
        expect(page.locator("#noteDrawer, #btnToggleNote")).to_have_count(0)
        page.click("#btnFullscreen")
        expect(page.locator("#btnFullscreen")).to_have_text("화면 복귀")
        page.click("#btnFullscreen")
        expect(page.locator("#btnFullscreen")).to_have_text("전체화면")
        page.click("#btnBookmark")
        page.wait_for_function("curBookState.bookmarks[0]?.bookmarked")
        page.click("#inkToggle")
        page.wait_for_timeout(400)
        svg = page.locator(".ink").first
        line = page.locator(".ink polyline")
        box = svg.bounding_box()
        x, y = box["x"] + 100, box["y"] + 100
        page.touchscreen.tap(x, y)
        expect(line).to_have_count(0)
        session = page.context.new_cdp_session(page)
        for event, dx in [("mousePressed", 0), ("mouseMoved", 100), ("mouseReleased", 200)]:
            session.send("Input.dispatchMouseEvent", dict(type=event, x=x+dx, y=y,
                         button="left", pointerType="pen", buttons=int(event != "mouseReleased")))
        expect(line).to_have_count(1)
        points = line.get_attribute("points")
        assert len(points.split()) == 2
        backup = page.evaluate("exportAllState(db)")
        page.click("#inkErase")
        page.mouse.click(x+80, y)
        expect(line).to_have_count(0)
        page.click("#inkUndo")
        expect(line).to_have_count(1)
        page.click("#inkVisible")
        expect(line).to_be_hidden()
        page.click("#inkVisible")
        for mode in ["double", "scroll", "single"]:
            page.click(f'[data-view="{mode}"]')
            expect(line).to_have_attribute("points", points)
        page.click("#btnZoomIn")
        expect(line).to_have_attribute("points", points)
        page.reload()
        page.wait_for_function("!!db")
        page.evaluate("book => openBook(book)", book)
        expect(line).to_have_count(1)
        page.evaluate("""async data => {
            await setState(db, 'book:demo', {});
            await importAllState(db, data);
            await openBook(curBook);
        }""", backup)
        expect(line).to_have_attribute("points", points)
        assert page.evaluate("curBookState.bookmarks[0].bookmarked")
        assert not errors, errors
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    test_highlighter()

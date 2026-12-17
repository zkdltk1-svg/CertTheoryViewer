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
        page.click("#inkToggle")
        page.click("#inkPen")
        expect(page.locator("#inkPalm")).to_have_text("팜리젝션 ON")
        expect(page.locator("#stageWrap")).to_have_css("touch-action", "none")
        page.wait_for_timeout(400)
        box = svg.bounding_box()
        x, y = box["x"] + 100, box["y"] + 210
        for event, dx in [("mousePressed", 0), ("mouseMoved", 80), ("mouseReleased", 160)]:
            session.send("Input.dispatchMouseEvent", dict(type=event, x=x+dx, y=y,
                         button="left", pointerType="pen", buttons=int(event != "mouseReleased")))
        expect(line).to_have_count(2)
        expect(line.last).to_have_attribute("stroke-opacity", "1")
        assert len(line.last.get_attribute("points").split()) >= 3
        def touch(kind, ids, shift=0):
            points = [dict(id=i, x=x+i*48+(shift if i == 2 else 0), y=y+60) for i in ids]
            session.send("Input.dispatchTouchEvent", dict(type=kind, touchPoints=points))

        # Simulate WebKit delivering Pencil touches after pointer cancellation.
        svg.evaluate("""svg=>{
          const {left,top}=svg.getBoundingClientRect();
          const point=x=>({clientX:left+x,clientY:top+90});
          const pointer=(type,x)=>svg.dispatchEvent(new PointerEvent(type,{
            ...point(x),pointerType:'pen',pointerId:9,buttons:1,cancelable:true
          }));
          const touch=(type,x)=>{
            const e=new Event(type,{cancelable:true,bubbles:true});
            e.changedTouches=[{touchType:'direct',identifier:1,...point(400)},
                              {touchType:'stylus',identifier:2,...point(x)}];
            svg.dispatchEvent(e);
          };
          pointer('pointerdown',20);
          touch('touchstart',20);
          pointer('pointermove',40);
          pointer('pointercancel',40);
          touch('touchmove',80);
          touch('touchend',100);
        }""")
        expect(line).to_have_count(3)
        assert 78 < line.last.evaluate("el=>el.getBoundingClientRect().width") < 82
        assert len(page.evaluate("exportAllState(db)")["state"]["book:demo"]["highlights"]["0"]) == 3

        touch("touchStart", [1, 2])
        touch("touchMove", [1, 2], 42)
        touch("touchEnd", [])
        touch("touchStart", [1, 2, 3])
        touch("touchEnd", [])
        touch("touchStart", [1, 2])
        page.wait_for_timeout(450)
        touch("touchEnd", [])
        expect(line).to_have_count(3)

        touch("touchStart", [1])
        page.wait_for_timeout(450)
        touch("touchStart", [1, 2])
        page.wait_for_timeout(145)
        touch("touchStart", [1, 2, 3])
        touch("touchEnd", [])
        expect(line).to_have_count(2)
        pen_backup = page.evaluate("exportAllState(db)")
        session.send("Input.dispatchTouchEvent", {"type":"touchStart","touchPoints":[dict(x=x+180,y=y)]})
        session.send("Input.dispatchTouchEvent", {"type":"touchMove","touchPoints":[dict(x=x,y=y-90)]})
        session.send("Input.dispatchTouchEvent", {"type":"touchEnd","touchPoints":[]})
        assert page.evaluate("curPageIdx === 0 && $('stageWrap').scrollTop === 0")
        expect(line).to_have_count(2)
        page.click("#inkErase")
        page.mouse.click(x+60, y+4)
        expect(line).to_have_count(1)
        page.click("#inkUndo")
        expect(line).to_have_count(2)
        page.click("#inkPalm")
        expect(page.locator("#stageWrap")).to_have_css("touch-action", "auto")
        touch("touchStart", [1, 2])
        touch("touchMove", [1, 2], 45)
        touch("touchEnd", [])
        expect(line).to_have_count(2)
        touch("touchStart", [1, 2])
        touch("touchEnd", [])
        expect(line).to_have_count(1)
        page.click("#inkClose")
        touch("touchStart", [1, 2])
        touch("touchEnd", [])
        expect(line).to_have_count(1)
        page.evaluate("""async data => {
            await importAllState(db, data);
            await openBook(curBook);
        }""", pen_backup)
        expect(line.last).to_have_attribute("stroke-opacity", "1")
        expect(line).to_have_count(2)
        assert not errors, errors
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    test_highlighter()

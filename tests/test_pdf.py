"""Run with PyMuPDF, Playwright and Chromium."""
import functools
import http.server
import shutil
import io
import json
import zipfile
import threading
from pathlib import Path
import fitz
from playwright.sync_api import sync_playwright, expect


class Quiet(http.server.SimpleHTTPRequestHandler):
    # Simulate a stale ZIP-only script alongside the new entry page.
    def do_GET(self):
        if self.path == "/app.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            self.wfile.write(b"throw Error('stale ZIP-only importer');")
            return
        super().do_GET()

    def log_message(self, *args):
        pass


def test_pdf():
    handler = functools.partial(Quiet, directory=str(Path(__file__).resolve().parents[1] / "app"))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 960, "height": 1280}, has_touch=True)
        page.set_default_timeout(7000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("dialog", lambda d: (print(d.message), d.accept()))
        page.on("console", lambda msg: print(msg.text) if msg.type in ("error","warning") else None)
        page.goto(f"http://127.0.0.1:{server.server_port}/?update=9")
        page.wait_for_function("!!db")
        doc = fitz.open()
        for n in range(1, 21):
            pg = doc.new_page(width=600, height=450 if n == 2 else 800)
            pg.insert_text((40, 100), "Theory " + str(n))
            if n == 2:
                pg.insert_text((40, 150), "전기회로", fontname="korea")
        # A scan large enough to exercise multiple Blob range requests.
        pixels = fitz.Pixmap(fitz.csRGB, 1000, 800, bytes([225, 240, 255])*800000, False)
        doc[3].insert_image(fitz.Rect(0, 0, 500, 400), pixmap=pixels)
        doc.set_toc([[1, "첫 장", 1], [2, "다음 <장>", 2]])
        pdf = dict(name="교재 <test>.pdf", mimeType="application/pdf", buffer=doc.tobytes())
        assert len(pdf["buffer"]) > 2_000_000
        page.set_input_files("#fileInputZip", pdf)
        expect(page.locator(".book-title")).to_have_text("교재 <test>")
        page.click(".btn-open")
        img = page.locator(".page-frame img")
        expect(img).to_have_count(1)
        page.wait_for_function("document.querySelector('.page-frame img')?.naturalWidth > 500")
        page.click("#btnToggleToc")
        expect(page.locator("#tocList button")).to_have_count(2)
        page.click("#pdfTab")
        page.fill("#query", "전기회로")
        page.press("#query", "Enter")
        page.click("#searchHits button")
        page.wait_for_function("curPageIdx===1 && document.querySelector('.page-frame img')?.naturalWidth>500")
        page.click("#inkToggle")
        page.click("#inkPen")
        page.wait_for_timeout(400)
        page.locator(".ink").click(position={"x":60,"y":60})
        expect(page.locator(".ink polyline")).to_have_count(1)
        page.click("#inkClose")
        page.click('[data-view="double"]')
        expect(img).to_have_count(2)
        page.click('[data-view="scroll"]')
        page.wait_for_function("document.querySelectorAll('.page-frame img').length>=2")
        assert img.count() < 20
        page.click('[data-view="single"]')
        page.wait_for_function("document.querySelector('.ink polyline')")
        page.evaluate("navigator.serviceWorker.ready.then(()=>true)")
        page.context.set_offline(True)
        page.reload()
        page.click(".btn-open")
        expect(page.locator(".ink polyline")).to_have_count(1)
        page.evaluate("goToPage(3)")
        expect(img).to_have_count(1)
        page.wait_for_function("document.querySelector('.page-frame img')?.naturalWidth>500")
        assert page.evaluate("""()=>{
            const c=document.createElement('canvas').getContext('2d');
            c.drawImage(document.querySelector('.page-frame img'),0,0);
            return c.getImageData(30,30,1,1).data[0] < 235;
        }""")
        page.click("#btnHome")
        page.click(".btn-del")
        expect(page.locator(".book-title")).to_have_count(0)
        assert page.evaluate("idbReq(db.transaction('pages').objectStore('pages').count())")==0
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('book.json', json.dumps(dict(format=1, id='zip-test', title='ZIP',
                       pages=[dict(file='page.png', w=1000, h=800)])))
            z.writestr('page.png', pixels.tobytes("png"))
        package = dict(name="sample.zip",mimeType="application/zip",buffer=archive.getvalue())
        mislabeled = dict(pdf, name="전기기기.wm", mimeType="application/zip")
        page.set_input_files("#fileInputZip", [package, mislabeled])
        expect(page.locator(".book-title")).to_have_count(2)
        page.locator(".book-card").filter(has_text="전기기기.wm").locator('.btn-open').click()
        page.wait_for_function("curBook?.preset==='pdf'")
        page.evaluate("goToPage(1)")
        expect(page.locator(".ink polyline")).to_have_count(1)
        page.click("#btnHome")
        page.locator(".book-card").filter(has_text="ZIP").locator('.btn-open').click()
        expect(page.locator("#pdfTab")).to_be_hidden()
        expect(img).to_have_count(1)
        assert not errors, errors
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    test_pdf()

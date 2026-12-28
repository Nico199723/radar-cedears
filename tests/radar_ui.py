"""Chrome real sobre la compilación de prueba, en un entorno descartable."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import threading

from playwright.sync_api import sync_playwright


def verify(browser,url,width):
    page=browser.new_page(viewport={"width":width,"height":950},locale='es-AR',timezone_id='America/Argentina/Buenos_Aires')
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.set_default_timeout(12000)
    page.goto(url)
    page.wait_for_selector('#assetRows tr[data-ticker]')
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    page.screenshot(path=f"ui/inicio-{width}.png")
    page.locator("#searchInput").fill("NVDA")
    first=page.locator('#assetRows [data-ticker="NVDA"] td').first
    box=page.locator(".signals-table")
    before=first.bounding_box()['x']
    box.evaluate("e=>e.scrollLeft=e.scrollWidth")
    assert abs(first.bounding_box()['x']-before)<2
    if width<800:
        assert box.evaluate('e=>e.scrollLeft>0')
    box.evaluate("e=>e.scrollLeft=0")
    score=page.locator('#assetRows [data-ticker="NVDA"] .score').inner_text()
    first.click()
    assert page.locator('.score-label').inner_text()==f'Score {score}/100'
    page.wait_for_selector('#priceChart svg')
    page.wait_for_selector('#scoreHistory svg')
    page.locator('#trackingButton').click()
    page.locator('#modalClose').click()
    page.locator('[data-tab="cartera"]').click()
    assert f'Score {score}/100' in page.locator('#watchRows').inner_text()
    for tab in ['sectores','rebotes','metodo','simulador']:
        page.locator(f'[data-tab="{tab}"]').click()
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"),tab
    assert 'SPY' in page.locator('#paperRisk').inner_text()
    assert 'NaN' not in page.locator('#pageSimulador').inner_text()
    page.locator('#pageSimulador').screenshot(path=f'ui/cartera-{width}.png')
    page.route('**/paper.json*',lambda route:route.abort())
    page.locator('#refreshButton').click()
    page.wait_for_function("document.getElementById('sourceStatus').textContent.includes('Error')")
    assert page.locator('#refreshButton').is_enabled()
    assert 'SPY' in page.locator('#paperRisk').inner_text()
    assert not errors, errors
    print(f'Chrome {width}px · NVDA y seguimiento coinciden, recarga parcial OK')
    page.close()


if __name__=='__main__':
    Path('ui').mkdir(exist_ok=True)
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory='docs'))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('google-chrome'))
            for width in (1440,390):
                verify(browser,f'http://127.0.0.1:{server.server_port}/',width)
            browser.close()
    finally:
        server.shutdown()

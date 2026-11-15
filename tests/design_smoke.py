"""Optional Chrome visual and responsive checks for the training interface."""
from pathlib import Path
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from emg_game.server import make_server


def main():
    with tempfile.TemporaryDirectory() as tmp:
        server=make_server(ROOT/'bundled_replay',0,Path(tmp)/'settings.json')
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True,
                    args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
                page=browser.new_page(viewport={'width':1440,'height':900})
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                expect(page.locator('#openSettings')).to_be_enabled(timeout=60000)
                expect(page.locator('.arena h1')).to_have_count(0)
                for w,h in [(1440,900),(1366,768),(1280,720),(1920,1080),(1024,768),(844,390),(700,900),(390,844)]:
                    page.set_viewport_size(dict(width=w,height=h))
                    page.wait_for_timeout(150)
                    arena=page.locator('.arena').bounding_box()
                    assert arena['y']+arena['height']<=h,(w,h,arena)
                    assert page.evaluate('() => document.documentElement.scrollWidth <= innerWidth'),(w,h,'horizontal overflow')
                    if w>800:
                        for selector in ['#start','#pause','#reset','#step']:
                            box=page.locator(selector).bounding_box()
                            assert box['y']+box['height']<=h,(w,h,selector,box)
                    print(f'{w}x{h}: arena fits; controls accessible; no horizontal overflow',flush=True)
                page.set_viewport_size(dict(width=1440,height=900))
                page.wait_for_timeout(200)
                page.screenshot(path=str(ROOT/'tests/design-desktop.png'))
                page.click('#step')
                expect(page.locator('#log tr')).to_have_count(1)
                page.click('#openSettings')
                expect(page.locator('#gameSettings')).to_be_visible()
                page.wait_for_timeout(220)
                page.screenshot(path=str(ROOT/'tests/design-settings.png'))
                page.click('#cancelSettings')
                page.set_viewport_size(dict(width=390,height=844))
                page.screenshot(path=str(ROOT/'tests/design-mobile.png'))
                page.emulate_media(reduced_motion='reduce')
                page.click('#openSettings')
                expect(page.locator('#gameSettings')).to_be_visible()
                assert page.locator('#gameSettings').evaluate('(el) => el.getBoundingClientRect().width <= innerWidth')
                page.click('#cancelSettings')
                assert not errors,errors
                browser.close()
                print('Design checks passed.',flush=True)
        finally:
            server.shutdown();server.server_close();thread.join(3)


if __name__=='__main__':main()

"""Render the production stage at settled progress values, without the app HUD."""
from pathlib import Path
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright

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
                page=browser.new_page(viewport=dict(width=1200,height=800))
                errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                page.route('**/app.js*',lambda route:route.fulfill(status=200,content_type='text/javascript',body=''))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                page.evaluate('''async()=>{
                  const {QuestArena}=await import('/arena3d.mjs');
                  const wrapper=document.createElement('div');wrapper.style.cssText='position:relative;width:1200px;height:800px';
                  const canvas=document.createElement('canvas'),overlay=document.createElement('canvas');
                  for(const el of [canvas,overlay]){el.width=1200;el.height=800;el.style.cssText='position:absolute;inset:0;width:1200px;height:800px';wrapper.append(el);}
                  document.body.replaceChildren(wrapper);
                  const arena=new QuestArena(canvas);await arena.ready;
                  window.paint=p=>arena.draw(overlay.getContext('2d'),1200,800,{progress:p,pulse:0,valid:true,angle:90,mode:'playing',now:performance.now(),reduced:true});
                }''')
                for progress in [0,.4,.75,1]:
                    page.evaluate('(p)=>window.paint(p)',progress)
                    page.screenshot(path=str(ROOT/f'tests/model-pose-{int(progress*100):03}.png'))
                assert not errors,errors
                browser.close();print('Production renderer checked at 0%, 40%, 75% and 100% progress.')
        finally:
            server.shutdown();server.server_close();thread.join(3)


if __name__=='__main__':main()

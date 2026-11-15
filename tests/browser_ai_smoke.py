"""Real Chrome/UI with explicit synthetic input; no physical-device performance claim."""
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from emg_game.server import make_server
from emg_game.live import validate_settings
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory() as tmp:
        server=make_server(ROOT/'bundled_replay',0,Path(tmp)/'settings.json')
        live=server.live;stop=threading.Event()
        def connect(settings):
            live.settings=validate_settings(settings);live.connected=True;live.errors={};live.rest=live.calibration=None;live.phase='none';live.reset()
        def feed():
            while not stop.wait(.08):
                if not live.connected:continue
                active=live.phase=='active'
                live.feed_emg([500 if active else 100,2000,500 if active else 100,2000])
                live.feed_pose(dict(angle=65 if active else 155,trunk=0,upper=0))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        feeder=threading.Thread(target=feed,daemon=True);feeder.start()
        try:
            with patch('emg_game.server.devices',return_value={'ports':[dict(device='COM3',description='Synthetic API fixture')],'error':None}),patch.object(live,'connect',side_effect=connect),sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
                page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                expect(page.locator('#openSettings')).to_be_enabled(timeout=60000)
                page.click('#openSettings');page.select_option('#inputMode','live');page.click('#connectDevices')
                page.click('#calRest');expect(page.locator('#calActive')).to_be_enabled(timeout=15000)
                page.click('#calActive');expect(page.locator('#calibrationStatus')).to_have_text('보정 완료. 팔을 편 상태에서 게임을 시작하세요.',timeout=15000)
                page.locator('#aiPanel').evaluate('(el)=>el.open=true')
                page.fill('#aiUser','P-browser');page.fill('#aiReviewer','reviewer-browser')
                page.check('#aiChannels');page.check('#aiResearch');page.select_option('#aiMode','shadow');page.select_option('#aiRole','calibration');page.click('#aiApply')
                expect(page.locator('#aiStatus')).to_contain_text('보정 수집')
                with live.lock:
                    for i,value in enumerate([-1.,1.]):
                        live.research.add('fixture-'+str(i),i,i+1,dict(emg=[value]*18,pose=[value]*15),int(value>0))
                expect(page.locator('#aiLabels select')).to_have_count(2,timeout=10000)
                for i in (0,1):
                    page.locator(f'select[aria-label="fixture-{i} 검토 라벨"]').select_option(str(i))
                    page.wait_for_timeout(200)
                page.click('#aiFreeze');expect(page.locator('#aiStatus')).to_contain_text('개인 모델 고정됨')
                page.select_option('#aiMode','ai');page.click('#aiApply');expect(page.locator('#aiStatus')).to_contain_text('개인 Ridge+RLS')
                page.screenshot(path=str(ROOT/'build/ai-settings-desktop.png'))
                page.click('#closeSettings');page.click('#start');expect(page.locator('#stateBadge')).to_have_text('진행 중')
                page.click('#pause');expect(page.locator('#stateBadge')).to_have_text('일시정지')
                page.click('#openSettings');page.fill('#aiReviewer','reviewer-browser')
                with live.lock:
                    live.research.add('eval-fixture',5,6,dict(emg=[1.]*18,pose=[1.]*15),1)
                expect(page.locator('#aiLabels select')).to_have_count(3,timeout=10000)
                page.locator('select[aria-label="eval-fixture 검토 라벨"]').select_option('1');page.wait_for_timeout(200)
                page.click('#aiFinalize');expect(page.locator('#aiReport')).to_contain_text('1/1회')
                page.click('#aiSave');page.wait_for_timeout(200)
                assert list((Path(tmp)/'research_sessions').glob('*.json'))
                page.set_viewport_size({'width':390,'height':844})
                assert page.locator('#gameSettings').evaluate('(el)=>el.getBoundingClientRect().width<=innerWidth')
                page.screenshot(path=str(ROOT/'build/ai-settings-mobile.png'))
                assert not errors,errors
                browser.close()
                print('Chrome AI: calibration, reviewer labels, freeze, AI scoring selection, start/pause, finalize, save, mobile passed.')
        finally:
            stop.set();server.shutdown();server.server_close();thread.join(3);feeder.join(3)


if __name__=='__main__':main()

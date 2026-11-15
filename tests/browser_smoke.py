"""Optional Chrome integration check: real WebGL UI, simulated device input."""
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from emg_game.live import validate_settings
from emg_game.server import make_server
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory() as tmp:
        server=make_server(ROOT/'bundled_replay',0,Path(tmp)/'settings.json')
        live=server.live
        stop=threading.Event()
        def connect(settings):
            with live.lock:
                live.settings=validate_settings(settings)
                live.connected=True
                live.errors={}
                live.calibration=live.rest=None
                live.phase='none'
                live.reset()
        def feed():
            while not stop.wait(.08):
                if not live.connected:continue
                active=live.phase=='active'
                live.feed_emg([500 if active else 100,2000,500 if active else 100,2000])
                live.feed_pose(dict(angle=65 if active else 155,trunk=0,upper=0))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        feeder=threading.Thread(target=feed,daemon=True);feeder.start()
        try:
            with patch('emg_game.server.devices',return_value={'ports':[dict(device='COM3',description='UI test fixture')],'error':None}), patch.object(live,'connect',side_effect=connect), sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True,
                    args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
                page=browser.new_page(viewport={'width':1440,'height':1080})
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                expect(page.locator("#openSettings")).to_be_enabled(timeout=60000)
                page.click('#openSettings')
                page.select_option('#inputMode','live')
                page.click('#connectDevices')
                expect(page.locator("#calRest")).to_be_enabled()
                page.click('#calRest')
                expect(page.locator("#calActive")).to_be_enabled(timeout=15000)
                page.click('#calActive')
                expect(page.locator('#calibrationStatus')).to_have_text('보정 완료. 팔을 편 상태에서 게임을 시작하세요.',timeout=15000)
                page.screenshot(path=str(ROOT/'tests/settings-preview.png'))
                page.click('#closeSettings')
                page.click('#start')
                expect(page.locator("#stateBadge")).to_have_text("진행 중")
                page.click('#pause')
                expect(page.locator("#stateBadge")).to_have_text("일시정지")
                page.click('#openSettings')
                page.select_option('#inputMode','replay')
                page.click('#closeSettings')
                expect(page.locator('#gameSettings')).not_to_be_visible()
                expect(page.locator('#inputModeLabel')).to_have_text('기록 재생')
                page.click('#step')
                expect(page.locator("#log tr")).to_have_count(1)
                assert not errors,errors
                browser.close()
                print('Chrome: WebGL, settings, calibration, live start/pause, replay switch passed.')
        finally:
            stop.set();server.shutdown();server.server_close();thread.join(3);feeder.join(3)


if __name__=='__main__':main()

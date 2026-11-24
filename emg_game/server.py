"""Local-only quest controller; the server awards progress from stored model events."""

import csv
import io
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .game_data import load_package
from .live import LiveSession, devices

UI_VERSION='rehab-quest-v27'

IMAGE_PATHS=frozenset(['/images/arm-wrestling-arena.png','/images/rep-quest-logo-v1.png','/images/rehab-quest-logo.png','/images/rehab-quest-logo-transparent.png'])
STATIC_FILES={
    '/':'index.html','/app.js':'app.js','/style.css':'style.css',
    '/settings.js':'settings.js','/ai.js':'ai.js',
    '/imported_model.mjs':'imported_model.mjs',
    '/models/quest_asset/manifest.json':'models/quest_asset/manifest.json',
    '/models/quest_asset/model.bin':'models/quest_asset/model.bin',
    '/models/quest_asset/diffuse.png':'models/quest_asset/diffuse.png',
    '/models/quest_asset/normal.png':'models/quest_asset/normal.png',
    '/models/quest_asset/roughness.png':'models/quest_asset/roughness.png',
    '/models/quest_asset/metallic.png':'models/quest_asset/metallic.png',
    '/arena3d.mjs':'arena3d.mjs','/arm_model.mjs':'arm_model.mjs','/arena_style.mjs':'arena_style.mjs',
    '/vendor/three.module.mjs':'vendor/three.module.mjs',
    '/vendor/three.core.mjs':'vendor/three.core.mjs',
    '/vendor/THREE-LICENSE.txt':'vendor/THREE-LICENSE.txt',
}


class QuestError(ValueError):
    pass


class Quest:
    def __init__(self, data):
        self.data=data
        self.people={p['group']:p for p in data['participants']}
        self.group=next(iter(self.people))
        self.goal=10
        self.generation=0
        self.reset()

    def reset(self):
        self.generation+=1
        self.cursor=0
        self.valid=0
        self.invalid=0
        self.streak=0
        self.best_streak=0
        self.seen=set()
        self.history=[]
        self.elapsed=0.
        self.mode='ready'

    def snapshot(self):
        events=self.people[self.group]['events']
        return {'generation':self.generation,'group':self.group,'person':self.people[self.group]['name'],
                'mode':self.mode,'goal':self.goal,'cursor':self.cursor,'event_count':len(events),
                'valid_count':self.valid,'invalid_count':self.invalid,'elapsed_s':self.elapsed,
                'streak':self.streak,'best_streak':self.best_streak,
                'current':events[self.cursor] if self.cursor<len(events) else None,'history':self.history[-16:]}

    def control(self, payload):
        if not isinstance(payload,dict) or set(payload)-{'action','group','goal','expected_cursor','generation'}:
            raise QuestError('알 수 없는 조작 요청입니다.')
        action=payload.get('action')
        if action=='configure':
            group=payload.get('group',self.group)
            goal=payload.get('goal',self.goal)
            if group not in self.people or type(goal) is not int or not 1<=goal<=50:
                raise QuestError('재생 대상과 목표 횟수를 확인하세요.')
            self.group,self.goal=group,goal
            self.reset()
        elif action=='reset':
            self.reset()
        elif action=='start':
            if self.mode not in ('ready','paused'):
                raise QuestError('새 퀘스트를 시작하려면 처음으로 돌아가세요.')
            self.mode='playing'
        elif action=='pause':
            if self.mode=='playing':
                self.mode='paused'
        elif action in ('advance','step'):
            expected=payload.get('expected_cursor')
            if type(expected) is not int or expected<0 or type(payload.get('generation')) is not int or payload['generation']!=self.generation:
                raise QuestError('재생 상태가 변경됐습니다. 화면을 새로 확인하세요.')
            if expected<self.cursor:
                return self.snapshot()
            if expected!=self.cursor:
                raise QuestError('반복 순서가 일치하지 않습니다.')
            if action=='advance' and self.mode!='playing':
                raise QuestError('재생 중에만 반복을 진행할 수 있습니다.')
            if action=='step' and self.mode not in ('ready','paused'):
                raise QuestError('한 회씩 보기는 일시정지 상태에서 사용하세요.')
            events=self.people[self.group]['events']
            if self.cursor>=len(events) or self.mode in ('complete','exhausted'):
                raise QuestError('이 기록의 재생이 종료됐습니다.')
            event=events[self.cursor]
            if event['id'] in self.seen:
                raise QuestError('이미 처리한 반복입니다.')
            self.seen.add(event['id'])
            if event['valid']==1 and event['emg_valid']==1 and event['pose_valid']==1:
                self.valid+=1
                self.streak+=1
                self.best_streak=max(self.best_streak,self.streak)
            else:
                self.invalid+=1
                self.streak=0
            self.history.append({k:event[k] for k in ('id','attempt_id','valid','emg_valid','pose_valid','reference_valid','rms1','rms2')})
            self.elapsed+=event['duration_s']
            self.cursor+=1
            if self.valid>=self.goal:
                self.mode='complete'
            elif self.cursor>=len(events):
                self.mode='exhausted'
            elif action=='step':
                self.mode='paused'
        else:
            raise QuestError('지원하지 않는 조작입니다.')
        return self.snapshot()

    def export(self):
        stream=io.StringIO(newline='')
        keys=['group','generation','goal','order','id','attempt_id','valid','emg_valid','pose_valid','reference_valid','rms1','rms2']
        writer=csv.DictWriter(stream,fieldnames=keys)
        writer.writeheader()
        for i,row in enumerate(self.history,1):
            writer.writerow({'group':self.group,'generation':self.generation,'goal':self.goal,
                             'order':i,**row})
        return ('\ufeff'+stream.getvalue()).encode('utf-8')


def make_server(package, port=8766, settings_path=None):
    data,manifest=load_package(package)
    quest=Quest(data)
    lock=threading.Lock()
    token=secrets.token_urlsafe(32)
    static=Path(__file__).parent/'static'
    live=LiveSession(settings_path)
    selected={'mode':'replay'}

    def snapshot():
        return live.snapshot() if selected['mode']=='live' else {**quest.snapshot(),'source':'replay'}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def host_ok(self):
            return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')

        def reply(self,status,body,mime='application/json; charset=utf-8',extra=None):
            if not isinstance(body,bytes):
                body=json.dumps(body,ensure_ascii=False,allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
            for key,value in (extra or {}).items():
                self.send_header(key,value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
                pass

        def do_GET(self):
            if not self.host_ok():
                return self.reply(403,{'error':'로컬 주소로 접속하세요.'})
            path=urlsplit(self.path).path
            if path in STATIC_FILES:
                name=STATIC_FILES[path]
                mime='text/html' if name=='index.html' else 'text/css' if name.endswith('.css') else 'application/json' if name.endswith('.json') else 'image/png' if name.endswith('.png') else 'application/octet-stream' if name.endswith('.bin') else 'text/plain' if name.endswith('.txt') else 'text/javascript'
                file=static/name
                if not file.is_file():
                    return self.reply(404,{'error':'3D 화면 파일이 누락됐습니다. 최신 프로젝트 파일을 확인하세요.'})
                return self.reply(200,file.read_bytes(),mime+('; charset=utf-8' if mime.startswith('text/') or mime=='application/json' else ''))
            if path in IMAGE_PATHS:
                asset=static/path.lstrip('/')
                if not asset.is_file():
                    return self.reply(404,{'error':'경기장 이미지를 찾을 수 없습니다.'})
                mime='image/svg+xml' if asset.suffix=='.svg' else 'image/png'
                return self.reply(200,asset.read_bytes(),mime)
            if path=='/api/devices':
                return self.reply(200,devices())
            if path=='/api/ai/export':
                with live.lock:
                    return self.reply(200,live.research.export(),extra={'Content-Disposition':'attachment; filename=quest_ai_session.json'})
            if path=='/api/camera.jpg':
                with live.lock:
                    jpeg=live.jpeg
                return self.reply(200,jpeg,'image/jpeg') if jpeg else self.reply(404,{'error':'카메라 준비 중'})
            with lock:
                if path=='/api/bootstrap':
                    return self.reply(200,{'token':token,'ui_version':UI_VERSION,'policy':data['policy'],'metrics':data['metrics'],
                        'participants':[{'group':p['group'],'name':p['name'],'event_count':len(p['events'])} for p in data['participants']],
                        'settings':live.settings,'state':snapshot()})
                if path=='/api/live/state':
                    return self.reply(200,live.snapshot())
                if path=='/api/state':
                    return self.reply(200,snapshot())
                if path=='/api/export':
                    if selected['mode']=='live':
                        with live.lock:
                            stream=io.StringIO(newline='')
                            keys=['id','attempt_id','valid','emg_valid','pose_valid','reference_valid','rms1','rms2','cancelled_at_s','reason']
                            writer=csv.DictWriter(stream,fieldnames=keys,extrasaction='ignore')
                            writer.writeheader()
                            completed = [(i, 0, row) for i, row in enumerate(live.history, 1)]
                            cancelled = [(row['completed_before'], 1, row) for row in live.cancelled]
                            writer.writerows(row for _, _, row in sorted(completed + cancelled, key=lambda item: item[:2]))
                        return self.reply(200,('\ufeff'+stream.getvalue()).encode('utf-8'),'text/csv; charset=utf-8',{'Content-Disposition':'attachment; filename="quest_live_log.csv"'})
                    return self.reply(200,quest.export(),'text/csv; charset=utf-8',{'Content-Disposition':'attachment; filename="quest_replay_log.csv"'})
            return self.reply(404,{'error':'경로를 찾을 수 없습니다.'})

        def do_POST(self):
            if not self.host_ok() or self.headers.get('X-Quest-Token')!=token:
                return self.reply(403,{'error':'이 게임 화면에서 다시 시도하세요.'})
            origin=self.headers.get('Origin')
            if origin and origin not in (f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'):
                return self.reply(403,{'error':'다른 페이지에서 게임을 조작할 수 없습니다.'})
            if self.path not in ('/api/control','/api/settings','/api/live/control','/api/ai/control'):
                return self.reply(404,{'error':'경로를 찾을 수 없습니다.'})
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=4096 or self.headers.get_content_type()!='application/json':
                    raise QuestError('조작 요청 형식이 올바르지 않습니다.')
                payload=json.loads(self.rfile.read(length))
                if not isinstance(payload,dict):
                    raise ValueError('JSON 객체가 필요합니다.')
                with lock:
                    if self.path=='/api/ai/control':
                        with live.lock:
                            if live.mode=='playing':
                                raise ValueError('Pause exercise before changing AI setup or reviewing labels.')
                            action=payload.get('action')
                            ai=live.research
                            if action=='configure' and set(payload)=={'action','settings'}:
                                ai.configure(payload['settings'])
                            elif action=='new' and set(payload)=={'action','user'}:
                                ai.new(payload['user'])
                            elif action=='review' and set(payload)=={'action','id','label','reviewer'}:
                                ai.review(payload['id'],payload['label'],payload['reviewer'])
                            elif action=='finalize' and set(payload)=={'action'}:
                                ai.finalize()
                            elif action=='freeze' and set(payload)=={'action'}:
                                ai.freeze()
                            elif action=='clear' and set(payload)=={'action'}:
                                ai.clear_personal()
                            elif action=='save' and set(payload)=={'action'}:
                                ai.save()
                            elif action=='restore' and set(payload)=={'action','session','user'}:
                                ai.restore(payload['session'],payload['user'])
                            else:
                                raise ValueError('Unknown AI operation.')
                            if action in ('configure','new','freeze','clear','restore','finalize'):
                                live.reset()
                    elif self.path=='/api/settings':
                        if set(payload)!={'mode'} or payload['mode'] not in ('live','replay'):
                            raise ValueError('입력 모드를 확인하세요.')
                        quest.control({'action':'pause'})
                        live.control({'action':'pause'})
                        if payload['mode']=='replay':
                            live.close()
                        selected['mode']=payload['mode']
                    elif self.path=='/api/live/control':
                        action=payload.get('action')
                        if action=='connect' and set(payload)=={'action','settings'}:
                            live.connect(payload['settings'])
                        elif action=='disconnect' and set(payload)=={'action'}:
                            live.close()
                        elif action=='calibrate' and set(payload)=={'action','phase'}:
                            with live.lock:
                                live.calibrate(payload['phase'])
                        else:
                            raise ValueError('장치 조작 요청을 확인하세요.')
                    elif selected['mode']=='live':
                        live.control(payload)
                    else:
                        quest.control(payload)
                    state=snapshot()
                return self.reply(200,state)
            except (ValueError,TypeError,KeyError,OSError,ImportError) as error:
                return self.reply(400,{'error':str(error)})

    class GameServer(ThreadingHTTPServer):
        def server_close(self):
            try:
                live.close()
            finally:
                super().server_close()

    server=GameServer(('127.0.0.1',port),Handler)
    server.live=live
    return server

"""Portable local launcher; assets and frozen model replay are bundled together."""
import argparse
import errno
import json
from pathlib import Path
import sys
import webbrowser

from .common import file_info, read_json, pose_model_path
from .game_data import load_package
from .server import make_server


def bundle_root():
    return Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))


def verify_bundle(root):
    root=Path(root).resolve()
    manifest=read_json(root/'bundle_manifest.json')
    if manifest.get('format')!='rep-quest-windows-v1': raise ValueError('Unsupported game bundle.')
    for name,expected in manifest['files'].items():
        target=(root/name).resolve()
        if not target.is_relative_to(root) or file_info(target)!=expected:
            raise ValueError(f'Bundled file missing or changed: {name}')
    data,_=load_package(root/'bundled_replay')
    asset=read_json(root/'emg_game/static/models/quest_asset/manifest.json')
    if asset.get('schema')!='quest-imported-arms-v1': raise ValueError('3D model is missing.')
    return {'files':len(manifest['files']),'participants':len(data['participants']),
            'repetitions':sum(len(p['events']) for p in data['participants']),
            'triangles':asset['triangle_count'],'ui_version':manifest['ui_version'],'metrics':data['metrics']}


def main():
    parser=argparse.ArgumentParser(description='REHAB QUEST local replay game')
    parser.add_argument('--verify-bundle',action='store_true')
    parser.add_argument('--verify-live',action='store_true')
    parser.add_argument('--port',type=int,default=8767)
    args=parser.parse_args()
    try:
        root=bundle_root();summary=verify_bundle(root)
        if 'models/live_ai.json' in read_json(root/'bundle_manifest.json')['files']:
            expected=read_json(root/'bundle_manifest.json')['files']['models/live_ai.json']
            if file_info(pose_model_path().parent/'live_ai.json')!=expected:
                raise ValueError('External AI model differs from this build.')
        if args.verify_live:
            from .ai_model import load_model
            ai_model=load_model(pose_model_path().parent/'live_ai.json')
            import cv2
            import serial.tools.list_ports
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision
            options=vision.PoseLandmarkerOptions(base_options=python.BaseOptions(
                model_asset_buffer=pose_model_path().read_bytes()))
            with vision.PoseLandmarker.create_from_options(options):
                pass
            print(json.dumps({'pose_model':'loaded','opencv':cv2.__version__,'serial_backend':'loaded','ai_artifact_sha256':ai_model['sha256']}))
            return 0
        if args.verify_bundle:
            print(json.dumps(summary,ensure_ascii=False));return 0
        if not 0<=args.port<=65535: raise ValueError('Invalid port.')
        settings=Path(sys.executable).parent/'settings.json' if getattr(sys,'frozen',False) else root/'settings.json'
        try:server=make_server(root/'bundled_replay',args.port,settings_path=settings)
        except OSError as error:
            if error.errno not in (errno.EADDRINUSE,10048) and getattr(error,'winerror',None)!=10048:raise
            server=make_server(root/'bundled_replay',0,settings_path=settings)
        url=f'http://127.0.0.1:{server.server_port}'
        print(f'REHAB QUEST: {url}\n기록 재생 게임 · 창을 닫거나 Ctrl+C로 종료합니다.',flush=True)
        webbrowser.open(url)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:server.server_close()
        return 0
    except (OSError,ValueError,KeyError,TypeError) as error:
        print(f'Game startup failed: {error}',file=sys.stderr,flush=True)
        if getattr(sys,'frozen',False) and not (args.verify_bundle or args.verify_live):
            try:input('Press Enter to close.')
            except EOFError:pass
        return 2


if __name__=='__main__':raise SystemExit(main())

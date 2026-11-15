"""Build the independent game with camera, serial and pose assets."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from emg_game.common import file_info
from emg_game.asset_model import prepare as prepare_asset
from emg_game.game_data import load_package
from emg_game.server import UI_VERSION


def build():
    prepare_asset(ROOT/'asset_model_config.json')
    load_package(ROOT/'bundled_replay')
    pose=ROOT/'models/pose_landmarker_lite.task'
    if not pose.is_file():raise ValueError('Run scripts/Setup-Live.ps1 before building.')
    payload=ROOT/'build/quest_payload'
    payload.mkdir(parents=True,exist_ok=True)
    files={}
    for base in ['emg_game/static','bundled_replay','models']:
        for path in (ROOT/base).rglob('*'):
            if not path.is_file() or (base=='models' and path.name!='live_ai.json'):continue
            relative=path.relative_to(ROOT).as_posix()
            target=payload/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,target)
            files[relative]=file_info(target)
    manifest={'format':'rep-quest-windows-v1','built_at_utc':datetime.now(timezone.utc).isoformat(),
              'ui_version':UI_VERSION,'live_inference':'rules_default_with_research_ridge_rls','files':files}
    (payload/'bundle_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    args=[sys.executable,'-m','PyInstaller','--noconfirm','--onefile','--console','--name','REHAB_QUEST',
          '--icon',str(ROOT/'emg_game/static/images/rehab-quest-logo-transparent.png'),'--paths',str(ROOT),'--distpath',str(ROOT/'dist/quest'),'--workpath',str(ROOT/'build/quest'),
          '--specpath',str(ROOT/'build/quest'),'--collect-all','mediapipe',
          '--hidden-import','serial.tools.list_ports_windows']
    for name in ['torch','tensorflow','pandas','sklearn','IPython','notebook','playwright','pytest']:
        args.extend(['--exclude-module',name])
    for name in [*files,'bundle_manifest.json']:
        args.extend(['--add-data',str(payload/name)+';'+str(Path(name).parent)])
    args.append(str(ROOT/'scripts/quest_desktop_entry.py'))
    subprocess.run(args,cwd=ROOT,check=True)
    executable=ROOT/'dist/quest/REHAB_QUEST.exe'
    (executable.parent/'models').mkdir(exist_ok=True)
    shutil.copy2(pose,executable.parent/'models'/pose.name)
    shutil.copy2(ROOT/'models/live_ai.json',executable.parent/'models/live_ai.json')
    result=subprocess.run([str(executable),'--verify-bundle'],check=True,capture_output=True,text=True,encoding='utf-8')
    live_result=subprocess.run([str(executable),'--verify-live'],check=True,capture_output=True,text=True,encoding='utf-8')
    release=ROOT/'releases';release.mkdir(exist_ok=True)
    (release/'models').mkdir(exist_ok=True)
    shutil.copy2(pose,release/'models'/pose.name)
    shutil.copy2(ROOT/'models/live_ai.json',release/'models/live_ai.json')
    target=release/'REHAB_QUEST.exe'
    try:
        shutil.copy2(executable,target)
    except PermissionError:
        target=release/'REHAB_QUEST_UPDATE.exe'
        shutil.copy2(executable,target)
    (release/'build_manifest.json').write_text(json.dumps(dict(filename=target.name,executable=file_info(target),bundle=manifest,
        verification=json.loads(result.stdout),live_verification=json.loads(live_result.stdout)),indent=2),encoding='utf-8')
    print('Built and verified:',target)
    shutil.copy2(executable,ROOT/'REHAB_QUEST.exe')
    print('Updated:',ROOT/'REHAB_QUEST.exe')


if __name__=='__main__':build()

"""Combine finalized feature-session reports, retaining user/session strata."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from emg_game.ai_features import digest,check
from emg_game.ai_model import metrics


def summarize(rows):
    return {key:metrics([(r['review']['label'],r[key]['valid'] if isinstance(r[key],dict) else r[key])
                        for r in rows if r[key] is not None],len(rows)) for key in ('rules','ridge','rls')}


def main():
    p=argparse.ArgumentParser();p.add_argument('--sessions',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    check(not args.output.exists(),'choose a new output path')
    rows=[];sources=[];seen=set()
    for path in sorted(args.sessions.glob('*.json')):
        data=json.loads(path.read_text(encoding='utf-8'));expected=data.pop('sha256',None)
        check(expected==digest(data),'session hash mismatch: '+path.name)
        if not data.get('finalized'):continue
        for r in data['records']:
            key=(data['artifact_sha256'],r['user'],r['session'],r['id'])
            check(key not in seen,'duplicate session/repetition');seen.add(key)
            if r['role']=='evaluation' and r['review'] and r['review']['label'] in (0,1):
                check(r['id'] not in data['frozen_ids'],'calibration/evaluation overlap');rows.append(r)
        sources.append(dict(file=path.name,sha256=expected,artifact=data['artifact_sha256']))
    artifacts=sorted(set(r['artifact_sha256'] for r in rows))
    result=dict(scope='reviewed local sessions; independent validation status must be established by study protocol',
                sources=sources,by_model={a:summarize([r for r in rows if r['artifact_sha256']==a]) for a in artifacts},
                by_user_session={f'{a}/{u}/{s}':summarize([r for r in rows if (r['artifact_sha256'],r['user'],r['session'])==(a,u,s)]) for a,u,s in sorted(set((r['artifact_sha256'],r['user'],r['session']) for r in rows))})
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(args.output)


if __name__=='__main__':main()

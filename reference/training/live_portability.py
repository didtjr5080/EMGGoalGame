"""Generate numerical reference cases in the training environment for the game runtime."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import scipy


def main():
    p=argparse.ArgumentParser();p.add_argument('--game-root',type=Path,required=True);p.add_argument('--model',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    sys.path.insert(0,str(args.game_root.resolve()))
    from emg_game.ai_model import load_model,predict,personalize
    model=load_model(args.model);rng=np.random.default_rng(42)
    vectors=[{key:(np.array(model[key]['mean'])+np.array(model[key]['scale'])*rng.normal(size=len(model[key]['mean']))).tolist() for key in ('emg','pose')} for _ in range(32)]
    personal=personalize(model,[dict(features=f,review=dict(label=i%2)) for i,f in enumerate(vectors[:6])])
    data=dict(artifact_sha256=model['sha256'],environment=dict(python=sys.version,numpy=np.__version__,scipy=scipy.__version__),
              calibration_features=vectors[:6],calibration_labels=[i%2 for i in range(6)],
              cases=[dict(features=f,global_prediction=predict(model,f),personal_prediction=predict(model,f,personal)) for f in vectors])
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(data,indent=2),encoding='utf-8');print(args.output)


if __name__=='__main__':main()

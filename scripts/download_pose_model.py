"""Download the official MediaPipe Pose Landmarker Lite model atomically."""
from pathlib import Path
from urllib.request import urlopen
import os
import tempfile

URL='https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task'
root=Path(__file__).resolve().parents[1]/'models'
root.mkdir(parents=True,exist_ok=True)
target=root/'pose_landmarker_lite.task'
if target.is_file():
    print('Pose model already installed:',target)
else:
    path=None
    try:
        with urlopen(URL,timeout=60) as response, tempfile.NamedTemporaryFile(dir=root,delete=False) as stream:
            path=Path(stream.name)
            while chunk:=response.read(1024*1024):stream.write(chunk)
        if path.stat().st_size < 1000000:raise ValueError('Incomplete pose model download.')
        os.replace(path,target)
        print('Pose model installed:',target)
    finally:
        if path is not None:path.unlink(missing_ok=True)

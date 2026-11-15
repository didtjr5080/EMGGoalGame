"""Small file helpers for the standalone game."""
import hashlib
import json
from pathlib import Path

class ContractError(ValueError):
    pass

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def file_info(path):
    path = Path(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            digest.update(chunk)
    return {"bytes":path.stat().st_size, "sha256":digest.hexdigest()}

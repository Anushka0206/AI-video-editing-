"""Download the MIT ONNX Community conversion. Verify SHA-256 before installation."""
import hashlib,json,urllib.request,shutil
from pathlib import Path
root=Path(__file__).resolve().parent
def verify(p,c):
    with p.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=c["sha256"]:
            raise ValueError(f"Unexpected model checksum: {p}")
if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("model",choices=["birefnet","modnet","yunet","sface"],default="birefnet",nargs="?")
    name=ap.parse_args().model
    if name in ("yunet","sface"):  # face models for --mode edit, listed in config/rules.yaml
        import yaml
        cfg=yaml.safe_load((root/"config/rules.yaml").read_text(encoding="utf-8"))["people"]["models"][name]
    else:
        cfg=json.loads((root/"config/segment.json").read_text())[name]
    path=root/cfg["path"]
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        tmp=path.with_suffix(".part")
        with urllib.request.urlopen(cfg["url"], timeout=120) as r,tmp.open("wb") as f:
            shutil.copyfileobj(r,f)
        verify(tmp,cfg)
        tmp.replace(path)
    verify(path,cfg)
    print("Verified",path)

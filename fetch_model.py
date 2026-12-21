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
    ap.add_argument("model",choices=["birefnet","modnet","yunet","sface","yoloworld"],default="birefnet",nargs="?")
    name=ap.parse_args().model
    if name in ("yunet","sface"):  # face models for --mode edit, listed in config/rules.yaml
        import yaml
        cfg=yaml.safe_load((root/"config/rules.yaml").read_text(encoding="utf-8"))["people"]["models"][name]
    elif name=="yoloworld":  # objects at the face for --mode edit (needs: pip install ultralytics)
        import yaml
        cfg=yaml.safe_load((root/"config/rules.yaml").read_text(encoding="utf-8"))["near_face"]["model"]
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
    # keep the source next to the file, so the hash can be checked against where it came from
    path.with_name(path.name+".source.json").write_text(json.dumps(dict(file=path.name,url=cfg["url"],sha256=cfg["sha256"]),indent=1)+"\n")
    print("Verified",path)

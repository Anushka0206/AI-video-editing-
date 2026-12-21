"""CPU cutout. Preserve multiple subjects and transparent detail."""
import subprocess,time,math
import cv2
import numpy as np
from . import compose,geom,media
from .schema import ROOT,read_json,write_json
from fetch_model import verify

def ranges(plan,c):
    flags=np.zeros(round(plan.duration*plan.fps),bool)
    for item in plan.items:
        if item.layer=="back":
            flags[max(0,math.floor((item.start-c["padding_s"])*plan.fps)):math.ceil((item.end+c["padding_s"])*plan.fps)]=True
    return flags

def load(name,c):
    if name=="mediapipe":
        import mediapipe as mp
        model=mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=c["model_selection"])
        return lambda rgb:model.process(rgb).segmentation_mask, model.close
    cfg=c[name]
    path=ROOT/cfg["path"]
    if not path.exists(): raise FileNotFoundError(path)
    if cfg.get("sha256"):verify(path,cfg)
    import onnxruntime as ort
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=c["threads"]
    if not cfg.get("arena",True):  # BiRefNet asks for 800 MB blocks; the arena rounds them up until memory runs out
        opts.enable_cpu_mem_arena=opts.enable_mem_pattern=False
    sess=ort.InferenceSession(str(path),opts,providers=["CPUExecutionProvider"])
    inp=sess.get_inputs()[0]
    side=cfg["size"]
    for v,target in zip(inp.shape,[1,3,side,side]):
        if isinstance(v,int) and v!=target: raise ValueError(f"Unexpected input {inp.shape}")
    def predict(rgb):
        x=cv2.resize(rgb,(side,side)).astype(np.float32)/255
        x=(x-np.float32(cfg["mean"]))/np.float32(cfg["std"])
        y=sess.run(None,{inp.name:np.ascontiguousarray(x.transpose(2,0,1)[None])})[-1].squeeze()
        if y.ndim!=2 or not np.isfinite(y).all():raise ValueError("invalid matte")
        if name=="birefnet" and (y.min()<0 or y.max()>1): y=1/(1+np.exp(-np.clip(y,-50,50)))
        return cv2.resize(y,(rgb.shape[1],rgb.shape[0]))
    return predict,lambda:None

def clean(alpha,gray,previous,boxes,c):
    alpha=np.clip(alpha,0,1).astype(np.float32)
    n,ids,stats,_=cv2.connectedComponentsWithStats((alpha>c["threshold"]).astype("uint8"))
    keep=stats[:,cv2.CC_STAT_AREA]>=alpha.size*c["small_fraction"]
    for x,y,r,b in boxes:
        area=ids[max(0,y):max(0,b),max(0,x):max(0,r)]
        if area.size:keep[np.bincount(area.ravel(),minlength=n).argmax()]=True
        if area.any():keep[np.bincount(area[area>0]).argmax()]=True
    keep[0]=True
    alpha[~keep[ids]]=0
    if previous is not None:
        old,old_gray=previous
        weight=c["temporal"]*np.exp(-cv2.absdiff(gray,old_gray).astype(np.float32)/c["motion_scale"]-np.abs(alpha-old)/c["alpha_delta"])
        alpha+=weight*(old-alpha)
    return alpha

def make_mask(video,plan,out,rules,faces=None,model=None):
    c=read_json(ROOT/"config/segment.json")
    c["model"]=model or c["model"]
    fps,size=plan.fps,(plan.width,plan.height)
    small=tuple(round(x*c["work_scale"]) for x in size)
    needed=ranges(plan,c)
    order=iter(c["order"][c["order"].index(c["model"]):])
    info=media.probe(video)
    black=np.zeros(size[::-1],np.uint8).tobytes()
    previous=last_seg=predict=None
    close=lambda:None
    rows=[]
    source=media.frames(video,fps,info["width"],info["height"])
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-",
                            "-vf", "scale=in_range=pc:out_range=pc,format=yuv420p", "-color_range", "pc", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "12", str(out)], stdin=subprocess.PIPE)
    try:
        last=np.flatnonzero(needed)
        for i,active in enumerate(needed):
            if not len(last) or i>last[-1]:
                enc.stdin.write(black)
                continue
            frame=next(source,None)
            if frame is None:raise ValueError(f"Video ended before mask frame {i}")
            if not active:
                previous=None
                enc.stdin.write(black)
                continue
            tick=time.perf_counter()
            t=i/fps
            seg=geom.segment_at(plan.segments,t)
            view=compose.reframe(frame,plan,t,rules,small)
            rgb=cv2.cvtColor(view,cv2.COLOR_BGR2RGB)
            gray=cv2.cvtColor(view,cv2.COLOR_BGR2GRAY)
            while True:
                if predict is None:
                    name=next(order,None)
                    if name is None:raise RuntimeError("All segmentation backends failed. Install requirements or run fetch_model.py")
                try:
                    if predict is None:predict,close=load(name,c)
                    a=predict(rgb)
                    if a is None or a.shape!=gray.shape:raise ValueError("Bad mask shape")
                    break
                except Exception as exc:
                    print(f"WARNING: {name}: {exc}. Trying next backend",flush=True)
                    close()
                    close=lambda:None
                    predict=previous=None
            boxes=[]
            if faces and faces.frames:
                for b in faces.frames[min(i,len(faces.frames)-1)].boxes:
                    coords=geom.to_output(b,seg,t,faces.width,faces.height,rules)
                    boxes.append([round(v*c["work_scale"]) for v in coords])
            alpha=clean(a,gray,previous if seg is last_seg else None,boxes,c)
            previous,last_seg=(alpha,gray),seg
            full=cv2.resize(alpha,size)
            if c["feather_px"]>0:full=cv2.GaussianBlur(full,(0,0),c["feather_px"])
            full=compose.motion_blur(full,plan,t,rules)
            enc.stdin.write(np.rint(full*255).astype(np.uint8).tobytes())
            ms=round(1000*(time.perf_counter()-tick),1)
            print(f"mask {i} {name} {ms} ms/frame",flush=True)
            rows.append(dict(frame=i,backend=name,ms=ms))
    finally:
        close()
        source.close()
        enc.stdin.close()
        status=enc.wait()
    if status:raise RuntimeError("FFmpeg mask encoding failed")
    write_json(out.with_suffix(".timing.json"),rows)

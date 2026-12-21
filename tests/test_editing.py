from conftest import make_faces,make_words,make_shots
import numpy as np
from pipeline import schema,make_plan,rulebook,geom,fill_templates,segment,compose
from types import SimpleNamespace as Obj

def sample(rules,keywords,face=(.35,.22,.65,.43)):
    timing=make_words("I don't feel comfortable with where I'm at. | | | Take action immediately. | | | Hold your ground.")
    f=make_faces(face)
    s=make_shots()
    c=rulebook.find_candidates(timing,s,rules,keywords,30)
    return f,make_plan.build(timing,f,s,c,None,rules,schema.load_style("finance"),201)

LOW_FACE=(.35,.36,.65,.56)

def test_automatic_layers_and_type(rules,keywords):
    f,p=sample(rules,keywords,LOW_FACE)
    hook=p.items[0]
    assert hook.kind=="hook_title" and hook.layer=="back"
    assert hook.template=="background_typography"
    assert 2<=len(hook.data["text"].split())<=4 and "don't" in hook.data["text"]
    assert any(geom.intersects(hook.box,b) for b in geom.faces_between(f,p.segments,.5,3,rules))
    assert all(it.layer=="front" for it in p.items if it.kind in ("stat_card","icon_pop","list_card"))
    assert all(110<=fill_templates.layout_item(it,p.style,rules)["min_px"]<=180 for it in p.items if it.kind in ("hook_title","keyword_text"))
    assert all(75<=fill_templates.layout_caption(g,p.style,rules)["px"]<=90 and len(g.words)<=3 for g in p.captions)
    assert len({i.data["idea"] for i in p.items})==len(p.items)
    assert " ".join(w.text for g in p.captions for w in g.words).startswith("I don't feel comfortable with where I'm at.")

def test_front_safety(rules,keywords):
    f,p=sample(rules,keywords)
    for obj in [x for x in p.items if x.layer=="front"]+p.captions:
        assert all(not geom.intersects(obj.box,b) for b in geom.faces_between(f,p.segments,obj.start,obj.end,rules))
        assert obj.box[1]>=192 and obj.box[3]<=1536 and obj.box[0]>=54 and obj.box[2]<=1026

def test_card(rules,keywords):
    f,p=sample(rules,keywords)
    cards=[x for x in p.items if x.kind=="icon_pop"]
    assert cards
    for x in cards:
        assert x.layer=="front" and x.template=="icon_card" and x.box[2]-x.box[0]>=760
        assert 50<=fill_templates.layout_item(x,p.style,rules)["min_px"]<=70
        assert 2<=len(x.data["text"].split())<=5
        assert p.style.icon_source=="noto"

def test_time_windows():
    flags=segment.ranges(Obj(fps=30,duration=5,items=[Obj(start=.5,end=3.,layer="back")]),{"padding_s":.3})
    assert np.where(flags)[0].tolist()==list(range(6,99))

def test_alpha():
    c=schema.read_json(schema.ROOT/"config/segment.json")
    a=np.zeros((200,200),np.float32)
    a[10:40,20:50]=1
    a[60:68,80:88]=.45
    a[100:102,100:102]=1
    a[130,90]=1
    b=segment.clean(a,np.zeros_like(a),None,[(99,99,103,103)],c)
    assert b[100,100]==1 and b[65,81]==np.float32(.45) and b[130,90]==0

def test_timestamp_reset():
    assert compose.filter_graph({"front":1,"back":1,"mask":1}).count("setpts=PTS-STARTPTS")==3

def line_shares(it,f,p,rules):
    d=fill_templates.layout_item(it,p.style,rules)
    hair=geom.faces_by_frame(f,p.segments,it.start,it.end,rules)
    mid=(it.box[0]+it.box[2])/2
    out=[]
    for text,(a,b) in zip(d["lines"],geom.title_bands(it.box,d["lines"],d["px"])):
        half=fill_templates.text_width(text,p.style.fonts)*d["px"]*d["squish"]/2
        out.append(geom.hidden_share(mid-half,a,mid+half,b,hair))
    return out

def test_every_back_title_line_is_readable(rules,keywords):
    f,p=sample(rules,keywords,LOW_FACE)
    back=[x for x in p.items if x.layer=="back"]
    assert back
    for it in back:
        assert max(line_shares(it,f,p,rules))<=rules["back_layer"]["plan_line_hidden"]
        assert it.box[1]>=192 and it.box[3]<=1152

def test_title_moves_in_front_when_the_head_is_too_high(rules,keywords):
    f,p=sample(rules,keywords)
    hook=p.items[0]
    assert hook.kind=="hook_title" and hook.layer=="front" and any(hook.id in w for w in p.warnings)

def test_short_title_uses_one_line_when_two_do_not_fit(rules):
    timing=make_words("Hormozi quote")
    style=make_plan.pick_style(schema.load_style("finance"),101)
    f=make_faces((.35,.25,.65,.41))
    item=schema.Item(id="k",kind="keyword_text",layer="back",start=2,end=4,box=(0,0,1,1),position="poster",template="",animation="smooth",data=dict(source="Hormozi quote",selected=""))
    assert make_plan.place_back(item,f,[schema.Segment(start=0,end=30,cx=.5,cy=.5)],style,rules)
    assert item.data["lines"]==["HORMOZI QUOTE"]

def test_hidden_share_uses_the_worst_frame():
    head=[400,300,600,500]
    assert geom.hidden_share(0,0,1000,100,[[head]])==0
    assert geom.hidden_share(420,380,580,420,[[],[head]])==1
    assert .1<geom.hidden_share(0,380,1000,420,[[head]])<.3

def test_grown_graphics_stay_inside_the_side_margin(rules):
    """The slow zoom on every graphic must not push a left or right card into the margin, also not at the 4 px steps QC looks at."""
    segments=[schema.Segment(start=0,end=30,cx=.5,cy=.5)]
    for kind,cfg in rules["graphics"].items():
        if "size" not in cfg: continue
        for side in ("left","right"):
            (x0,_,x1,_),_,_=make_plan.place(kind,2,4,make_faces((.35,.15,.65,.3)),segments,rules,side)
            grow=(x1-x0)*.009
            assert x0-grow>=56 and x1+grow<=1024

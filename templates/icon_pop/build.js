  T.icon_pop=function(box,it,t){
    box.classList.add("panel");
    const art=el("art",box), label=el("label",box),icon=P.icons[it.data.icon];
    label.style.fontSize=it.data.px+"px";
    for(const s of it.data.lines)el("row",label,s).style.transform="scaleX("+it.data.squish+")";
    const anim=lottie.loadAnimation({container:art,renderer:"svg",loop:false,autoplay:false,animationData:icon.data});
    drive(0,Math.min(icon.data.op-icon.data.ip-1,(t.b-t.a)*icon.data.fr),t.a,t.b-t.a,"none",v=>anim.goToAndStop(v,true));
    tl.fromTo(art,{scale:.72,rotation:-8},{scale:1,rotation:0,duration:.42,ease:"back.out(1.5)"},t.a);
  };

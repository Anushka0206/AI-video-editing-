  function kinetic(box,it,t){
    let i=0;
    const total=it.data.lines.join(" ").split(" ").length;
    box.style.fontSize=it.data.px+"px";
    for(const line of it.data.lines){
      const row=el("row",box);
      row.style.transform="scaleX("+(it.data.squish||1)+")";
      for (const word of line.split(" ")){
        const glyph=el("glyph",row,word);
        if(i===total-1) glyph.style.color="var(--glow)";
        tl.fromTo(glyph,{opacity:0,y:14},{opacity:1,y:0,duration:.27,ease:"power3.out"},t.a+.045+i*.095);
        i++;
      }
    }
  }
  T.hook_title=T.keyword_text=kinetic;

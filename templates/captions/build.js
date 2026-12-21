  T.captions = function () {
    const [x0, y0, x1, y1] = P.captions_box, host = el("", root), kind = S.captions;
    const glow = getComputedStyle(root).getPropertyValue("--glow").trim();
    host.id = "captions";
    host.style.cssText = `left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px`;
    P.captions.forEach(g => {
      const group = el("group", host);
      const [x,y,r,b]=g.box?.length ? g.box : P.captions_box;
      group.style.cssText="left:"+(x-x0)+"px;top:"+(y-y0)+"px;width:"+(r-x)+"px;height:"+(b-y)+"px;transform:scaleX("+(g.scale_x||1)+")";
      group.style.fontSize = g.px + "px";
      let k = 0;
      g.rows.forEach(n => {
        const line = el("line", group);
        for (let i = 0; i < n; i++, k++) {
          const w = g.words[k], next = g.words[k + 1], word = el("w", line);
          const chip = kind === "box" ? el("chip", word) : null, text = el("t onvideo", word, w.text);
          const on = Math.max(g.start, w.start), off = next ? Math.max(on + .02, next.start) : g.end;
          if (chip) {
            tl.set(chip, { opacity: 1 }, on);
            tl.set(chip, { opacity: 0 }, off);
            tl.set(text, { color: C.on_accent, webkitTextStrokeColor: "rgba(0,0,0,0)" }, on);
            tl.set(text, { color: "#ffffff", webkitTextStrokeColor: "rgba(8,8,10,.82)" }, off);
          } else {
            tl.set(text, { color: glow }, on);
            tl.set(text, { color: "#ffffff" }, off);
          }
          tl.fromTo(text,{scale:1},{scale:1.065,yoyo:true,repeat:1,duration:Math.min(.09,(off-on)/2),ease:"sine.out",immediateRender:false},on);
          if (kind === "pop") tl.fromTo(word, { scale: .8, y: 8, opacity: 0 }, { scale: 1, y: 0, opacity: 1, duration: .18, ease: "back.out(2)", immediateRender: false }, on);
        }
      });
      if (kind === "pop") gsap.set(group.querySelectorAll(".w"), { opacity: 0 });
      tl.set(group, { autoAlpha: 1 }, g.start);
      tl.set(group, { autoAlpha: 0 }, g.end);
    });
  };

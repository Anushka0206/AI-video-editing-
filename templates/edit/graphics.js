  // cutout events (back layer: behind the person) and headline events (front layer)
  function headline(h, parent) {
    const b = h.headline_block, [x0, y0, x1, y1] = b.box, f = b.fix_style || {};
    const g = el("headline", parent);
    g.style.cssText = `left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;font-family:${P.font_stack};letter-spacing:${P.letter_spacing}em;line-height:${P.line_height}`;
    b.lines.forEach(line => {
      const row = el("hl", g);
      line.forEach(i => {
        const w = b.words[i], cell = el("hw", row, w.text);
        cell.style.cssText = `font-size:${w.px}px;font-weight:${w.weight};color:${b.colour};margin:0 ${P.word_gap / 2}em`;
        if (f.shadow) cell.style.textShadow = `${f.shadow.x}px ${f.shadow.y}px ${f.shadow.blur}px ${rgba(f.shadow.colour, f.shadow.alpha)}`;
        if (f.stroke) { cell.style.webkitTextStroke = `${f.stroke.px}px ${f.stroke.colour}`; cell.style.paintOrder = "stroke fill"; }
      });
    });
    return g;
  }
  function show(g, a, z, anim, fade) {
    const on = sec(a), off = sec(z);
    tl.set(g, { autoAlpha: 1 }, on);
    tl.fromTo(g, anim.from, { scale: 1, y: 0, opacity: 1, duration: anim.duration, ease: anim.ease, immediateRender: false }, on);
    tl.to(g, { opacity: 0, duration: fade, ease: "power2.in" }, off - fade);
    tl.set(g, { autoAlpha: 0 }, off);
  }
  if (P.layer === "back") P.events.filter(e => e.type === "cutout").forEach(e => {
    const fps = P.fps;
    if (e.background) {
      const bg = el("bg", root), B = e.background;
      bg.style.background = `linear-gradient(160deg, ${B.from_colour}, ${B.to_colour})`;
      B.blobs.forEach(b => {
        const d = el("blob", bg), r = b.r * P.width;
        d.style.cssText = `left:${b.x * P.width - r}px;top:${b.y * P.height - r}px;width:${2 * r}px;height:${2 * r}px;background:radial-gradient(circle, ${rgba(b.colour, b.alpha)}, rgba(0,0,0,0) 70%)`;
      });
      const on = sec(e.start_frame), off = sec(e.end_frame), p = e.person;
      tl.set(bg, { autoAlpha: 1 }, on);
      tl.fromTo(bg, { opacity: 0 }, { opacity: 1, duration: p.enter_frames / fps, ease: "power2.out", immediateRender: false }, on);
      tl.to(bg, { opacity: 0, duration: p.exit_frames / fps, ease: "power2.in" }, off - p.exit_frames / fps);
      tl.set(bg, { autoAlpha: 0 }, off);
    }
    if (e.headline_block) show(headline(e, root), e.start_frame, e.end_frame, e.headline_block.anim, e.headline_block.anim.fade_s);
  });
  if (P.layer === "front") P.events.filter(e => e.type === "headline").forEach(e => show(headline(e, root), e.start_frame, e.end_frame, e.headline_block.anim, e.headline_block.anim.fade_s));

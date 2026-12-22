  // caption_group events: every word is there from the start of its group at "unspoken" opacity and becomes fully visible when it starts
  P.events.filter(e => e.type === "caption_group" && P.layer === "front").forEach(e => {
    const [x0, y0, x1, y1] = e.box, f = e.fix_style || {};
    const g = el("group", root);
    g.style.cssText = `left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;font-family:${P.font_stack};letter-spacing:${P.letter_spacing}em;line-height:${P.line_height}`;
    if (f.box || f.pill) {
      const b = f.box || f.pill, plate = el("plate", g);
      plate.style.cssText = `left:${-b.pad_x_px}px;right:${-b.pad_x_px}px;top:${-b.pad_y_px}px;bottom:${-b.pad_y_px}px;border-radius:${b.radius_px}px;background:${f.box ? rgba(b.colour, b.alpha) : b.colour}`;
    }
    const spans = {};
    e.lines.forEach(line => {
      const row = el("line", g);
      line.forEach(i => {
        const w = e.words.find(x => x.i === i), cell = el("w", row);
        if (w.box_colour) el("chip", cell).style.background = w.box_colour;
        const t = el("t", cell, w.text);
        cell.style.fontSize = w.px + "px";   // the gap between words is in em of the word beside it
        cell.style.margin = `0 ${P.word_gap / 2}em`;
        t.style.cssText = `font-weight:${w.weight};color:${w.colour}`;
        if (f.shadow) t.style.textShadow = `${f.shadow.x}px ${f.shadow.y}px ${f.shadow.blur}px ${rgba(f.shadow.colour, f.shadow.alpha)}`;
        if (f.stroke) { t.style.webkitTextStroke = `${f.stroke.px}px ${f.stroke.colour}`; t.style.paintOrder = "stroke fill"; }
        cell.style.opacity = e.unspoken_opacity;
        spans[i] = { cell, w };
      });
    });
    const A = e.animation, on = sec(e.start_frame), off = sec(e.end_frame), out = Math.min(A.exit.duration, Math.max(0, off - on));
    tl.set(g, { autoAlpha: 1 }, on);
    tl.fromTo(g, A.entry.from, { scale: 1, y: 0, opacity: 1, duration: A.entry.duration, ease: A.entry.ease, immediateRender: false }, on);
    tl.to(g, { ...A.exit.to, duration: out, ease: A.exit.ease }, off - out);
    tl.set(g, { autoAlpha: 0 }, off);
    e.words.forEach(w => {
      const { cell } = spans[w.i], at = sec(Math.max(w.start_frame, e.start_frame));
      tl.set(cell, { opacity: 1 }, at);
      if (w.role === "punch") {
        tl.fromTo(cell, A.punch.from, { scale: 1, y: 0, duration: A.punch.duration, ease: A.punch.ease, immediateRender: false }, at);
        if (w.box_colour) tl.fromTo(cell.querySelector(".chip"), { clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)", duration: A.box_wipe_s, ease: "power2.out", immediateRender: false }, at);
      } else {
        tl.fromTo(cell, A.word.from, { scale: 1, y: 0, duration: A.word.duration, ease: A.word.ease, immediateRender: false }, at);
        if (w.role) tl.fromTo(cell, { scale: 1 }, { scale: P.pop_scale, duration: P.pop_s, yoyo: true, repeat: 1, ease: "sine.out", immediateRender: false }, at + A.word.duration);
      }
    });
  });

  // caption_group events: every word is there from the start of its group at "unspoken" opacity and becomes fully visible when it starts
  P.events.filter(e => e.type === "caption_group").forEach(e => {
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
    tl.set(g, { autoAlpha: 1 }, sec(e.start_frame));
    tl.set(g, { autoAlpha: 0 }, sec(e.end_frame));
    e.words.forEach(w => {
      const { cell } = spans[w.i];
      tl.set(cell, { opacity: 1 }, sec(Math.max(w.start_frame, e.start_frame)));
      if (w.role) tl.fromTo(cell, { scale: 1 }, { scale: P.pop_scale, duration: P.pop_s, yoyo: true, repeat: 1, ease: "sine.out", immediateRender: false }, sec(Math.max(w.start_frame, e.start_frame)));
    });
  });

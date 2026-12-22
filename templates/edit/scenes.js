  // scene events (cutaways), popin events and transitions of the timeline. All motion comes from P.presets / P.styles / P.exit (config/rules.yaml).
  const HOME = { opacity: 1, scale: 1, scaleX: 1, x: 0, y: 0, xPercent: 0, filter: "blur(0px)", clipPath: "inset(0% 0% 0% 0%)" };
  const homeOf = from => Object.fromEntries(Object.keys(from).map(k => [k, HOME[k]]));
  function enter(node, preset, at) {
    tl.fromTo(node, preset.from, { ...homeOf(preset.from), duration: preset.duration, ease: preset.ease, immediateRender: false }, at);
  }
  function leave(node, at) {
    tl.to(node, { ...P.exit.to, duration: P.exit.duration, ease: P.exit.ease }, at);
  }
  function blobs(parent, B) {
    parent.style.background = `linear-gradient(160deg, ${B.from_colour}, ${B.to_colour})`;
    B.blobs.forEach(b => {
      const d = el("blob", parent), r = b.r * P.width;
      d.style.cssText = `left:${b.x * P.width - r}px;top:${b.y * P.height - r}px;width:${2 * r}px;height:${2 * r}px;background:radial-gradient(circle, ${rgba(b.colour, b.alpha)}, rgba(0,0,0,0) 70%)`;
    });
  }
  function build(e, scene) {
    const [x0, y0, x1, y1] = e.area, area = el("sarea", scene), nodes = [];
    area.style.cssText = `left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;font-family:${P.font_stack};letter-spacing:${P.letter_spacing}em`;
    const box = el(`c c-${e.container} ` + e.decor.map(d => "d-" + d).join(" "), area);
    const text = (cls, parent, s, px) => { const t = el(cls, parent, s); t.style.fontSize = (px || e.px) + "px"; return t; };
    if (e.number) {
      const n = e.number, wrap = el("num", box), big = text("big", wrap, "", e.number_px);
      if (n.unit) text("unit", wrap, n.unit, e.number_px);
      if (n.label) text("label", box, n.label, e.px);
      const fmt = v => v.toLocaleString("en-US", { minimumFractionDigits: n.decimals, maximumFractionDigits: n.decimals });
      const counter = { v: 0 };
      big.textContent = fmt(0);
      tl.to(counter, { v: n.value, duration: (n.roll_to - n.roll_from) / P.fps, ease: n.ease, onUpdate: () => { big.textContent = fmt(counter.v); } }, sec(n.roll_from));
      nodes.push([wrap, n.roll_from]);
    } else if (e.title) {
      nodes.push([text("title", box, e.title, e.title_px), e.start_frame]);
    } else if (e.kind === "compare_split") {
      e.items.forEach(it => {
        const half = el(`half ${it.side}`, box);
        text("t", half, it.text);
        nodes.push([half, it.at_frame]);
      });
    } else {
      e.items.forEach((it, i) => {
        const row = el(e.kind === "process_flow" ? "step" : e.kind.startsWith("phone") ? `bubble ${i % 2 ? "r" : "l"}` : "row", box);
        if (/list|process|cards/.test(e.kind)) text("chip", row, String(i + 1), e.px);
        text("t", row, it.text);
        if (e.kind === "process_flow" && i < e.items.length - 1) el("arrow", box, "↓").style.fontSize = e.px + "px";
        nodes.push([row, it.at_frame]);
        if (e.kind.startsWith("phone")) typingDots(box, row, e, it, i);
      });
    }
    nodes.forEach(([node, at]) => { tl.set(node, { opacity: 0 }, 0); enter(node, e.motion.item, sec(at)); });
  }
  // three dots before a chat bubble: shown for lead_s, bouncing one after the other, then replaced by the bubble
  function typingDots(box, row, e, it, i) {
    const t = e.motion.typing, dots = el(`bubble ${i % 2 ? "r" : "l"} typing`, box), at = sec(it.at_frame);
    dots.style.fontSize = e.px + "px";                     // the dots are sized in em: without a size they follow the page default and are a few pixels wide
    box.insertBefore(dots, row);
    const list = [];
    for (let d = 0; d < t.dots; d++) { const dot = el("dot", dots); dot.style.width = dot.style.height = t.dot_em + "em"; list.push(dot); }
    tl.set(dots, { display: "none" }, 0);
    tl.set(dots, { display: "flex", opacity: 1 }, Math.max(0, at - t.lead_s));
    list.forEach((dot, d) => tl.fromTo(dot, { y: 0 }, { y: "-" + t.dot_em + "em", duration: t.pulse_s, repeat: 1, yoyo: true, ease: "sine.inOut" }, Math.max(0, at - t.lead_s) + d * t.step_s));
    tl.set(dots, { display: "none" }, at);
  }
  if (P.layer === "scene") P.events.filter(e => e.type === "scene").forEach(e => {
    const scene = el("scene", root), bg = el("sbg", scene);
    blobs(bg, e.background);
    if (e.decor.includes("grain")) el("grain", scene);
    if (e.decor.includes("accent_shapes")) { el("shape a", scene); el("shape b", scene); }
    build(e, scene);
    const a = sec(e.start_frame), z = sec(e.end_frame), tin = e.transition_in, tout = e.transition_out;
    const ins = P.styles[tin.kind].in, outs = P.styles[tout.kind].out;
    tl.set(scene, { autoAlpha: 1 }, a);
    tl.fromTo(scene, ins.from, { ...ins.to, duration: sec(tin.frames), ease: ins.ease, immediateRender: false }, a);
    tl.fromTo(scene, outs.from, { ...outs.to, duration: sec(tout.frames), ease: outs.ease, immediateRender: false }, z - sec(tout.frames));
    tl.set(scene, { autoAlpha: 0 }, z);
  });
  // pop-ins and the flash into the key point (front layer, under the captions in the stacking order)
  if (P.layer === "front") {
    P.events.filter(e => e.type === "popin").forEach(e => {
      const [x0, y0, x1, y1] = e.box, node = el(`popin ${e.kind}`, root);
      node.style.cssText = `left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;background:${e.colour};border-radius:${e.kind === "icon" ? "50%" : e.chip.radius * (y1 - y0)}px;font-family:${P.font_stack};font-size:${e.label_px}px;color:${e.text_colour}`;
      if (e.icon) {
        const NS = "http:/" + "/www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("class", "glyph");
        svg.style.cssText = `stroke:${e.text_colour};${e.kind === "icon" ? "" : `height:${(y1 - y0) / 2}px;width:${(y1 - y0) / 2}px;margin-right:${e.chip.gap}em`}`;
        e.icon.paths.forEach(d => { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); svg.appendChild(p); });
        node.appendChild(svg);
      }
      if (e.label) el("lab", node, e.label).style.fontWeight = P.label_weight;
      const a = sec(e.start_frame), z = sec(e.end_frame);
      tl.set(node, { autoAlpha: 1 }, a);
      enter(node, e.motion, a);
      leave(node, z - P.exit.duration);
      tl.set(node, { autoAlpha: 0 }, z);
    });
    P.events.filter(e => e.type === "reaction").forEach(e => {
      const [x0, y0, x1, y1] = e.box, node = el("popin reaction", root);
      node.style.cssText = `left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;background:${e.colour};color:${e.text_colour};border-radius:${e.radius * (y1 - y0)}px;font-family:${P.font_stack};font-size:${e.px}px;font-weight:${P.label_weight};transform:rotate(${e.tilt}deg)`;
      el("lab", node, e.glyph || e.label);
      const a = sec(e.start_frame), z = sec(e.end_frame);
      tl.set(node, { autoAlpha: 1 }, a);
      enter(node, e.motion, a);
      leave(node, z - P.exit.duration);
      tl.set(node, { autoAlpha: 0 }, z);
    });
    P.events.filter(e => e.type === "comment_stack").forEach(e => {
      const a = sec(e.start_frame), z = sec(e.end_frame);
      e.cards.forEach(c => {
        const [x0, y0, x1, y1] = c.box, node = el("popin ccard", root), h = y1 - y0;
        node.style.cssText = `left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${h}px;background:${e.colour};color:${e.text_colour};border-radius:${e.radius * e.px}px;border-left:${Math.round(e.px * e.bar_em)}px solid ${e.bar_colour};box-sizing:border-box;justify-content:flex-start;padding:0 ${e.px * e.side_pad_em}px;overflow:hidden;font-family:${P.font_stack};font-size:${e.px}px;font-weight:${P.label_weight}`;
        el("lab", node, c.text);
        tl.set(node, { autoAlpha: 1 }, sec(c.at_frame));
        enter(node, e.motion, sec(c.at_frame));
        leave(node, z - P.exit.duration);
        tl.set(node, { autoAlpha: 0 }, z);
      });
    });
    P.events.filter(e => e.type === "transition" && e.kind === "flash_cut").forEach(e => {
      const f = el("flash", root), on = sec(e.start_frame), half = sec(e.frames) / 2;
      f.style.background = P.roles[e.colour];
      tl.set(f, { autoAlpha: 1, opacity: 0 }, on);
      tl.to(f, { opacity: e.peak, duration: half, ease: "power2.out" }, on);
      tl.to(f, { opacity: 0, duration: half, ease: "power2.in" }, on + half);
      tl.set(f, { autoAlpha: 0 }, on + 2 * half);
    });
  }

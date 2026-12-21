T.fullscreen_text = (box, s) => {
  const ground = el("ground", box);
  if (s.from_flood) tl.fromTo(ground, { backgroundColor: B.accent }, { backgroundColor: B.paper, duration: .4, ease: "power2.inOut" }, s.start);
  [[-420, -330, 1050, 260, 130], [520, 1240, 1150, -240, -150]].forEach(([x, y, d, dx, dy]) => {
    const b = el("blob", box);
    b.style.cssText = `left:${x}px;top:${y}px;width:${d}px;height:${d}px`;
    tl.fromTo(b, { x: -dx * .5, y: -dy * .5, scale: .8 }, { x: dx * .5, y: dy * .5, scale: 1.05, duration: s.end - s.start, ease: "sine.inOut" }, s.start);
  });
  s.groups.forEach(g => type(box, g, s.band));
};

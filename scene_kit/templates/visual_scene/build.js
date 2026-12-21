T.visual_scene = (box, s) => {
  const ground = el("ground", box);
  if (s.from_flood) tl.fromTo(ground, { backgroundColor: B.accent }, { backgroundColor: B.paper, duration: .4, ease: "power2.inOut" }, s.start);
  s.groups.forEach(g => type(box, g, s.band));
};

  T.list_card = function (box, it, t) {
    if (it.template === "badge") box.classList.add("panel");
    const mark = el("mark", box, it.data.marker), text = el("text", box);
    mark.style.fontSize = it.data.marker_px + "px";
    text.style.fontSize = it.data.px + "px";
    tl.fromTo(mark, { scale: .5, opacity: 0 }, { scale: 1, opacity: 1, duration: .45 / S.speed, ease: "back.out(1.6)" }, t.a + .12);
    it.data.lines.forEach((x, i) => {
      tl.fromTo(el("row", text, x), { x: 26, opacity: 0 }, { x: 0, opacity: 1, duration: .4 / S.speed, ease: "power3.out" }, t.a + .2 + i * .1);
    });
  };

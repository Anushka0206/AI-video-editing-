  T.stat_card = function (box, it, t) {
    const d = it.data, kind = it.template, count = Math.min(.9, (t.b - t.a) * .45);
    if (kind !== "bold_line") box.classList.add("panel");
    const split = kind === "split_accent";

    let svg;
    if (kind === "ring") {
      box.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 100 100"><circle class="bg" cx="50" cy="50" r="42"/><circle class="fg" cx="50" cy="50" r="42" pathLength="100" stroke-dasharray="0 100"/></svg>');
      svg = box.querySelector(".fg");
    }
    const left = split ? el("left", box) : kind === "ring" ? el("col", box) : box;
    const num = el("num" + (kind === "bold_line" ? " onvideo" : ""), left);
    num.style.fontSize = d.number_px + "px";
    if (d.before) el("q", num, d.before);
    const val = el("val", num);
    el("ghost", val, d.number);
    const live = el("live", val, d.number);
    if (d.suffix) el("unit", num, d.suffix);
    if (d.after) el("q", num, d.after);
    if (d.label) {
      const label = el("label", split ? el("right", box) : left);
      label.style.fontSize = d.label_px + "px";
      d.label_lines.forEach(x => el("row", label, x));
    }

    // count up only plain whole numbers; everything else is shown exactly as spoken
    const sign = d.number.endsWith("%") ? "%" : "";
    if (d.count_to !== null && d.count_to > 3)
      drive(0, d.count_to, t.ready, count, "power3.out", v => { live.textContent = Math.round(v) + sign; });
    if (svg) drive(0, d.percent, t.ready, count, "power3.out", v => { svg.setAttribute("stroke-dasharray", v + " 100"); svg.style.opacity = v > .5 ? 1 : 0; });
    if (kind === "panel_bar" && d.percent !== null) {
      box.classList.add("hasbar");
      const fill = el("fill", el("track", box));
      tl.fromTo(fill, { scaleX: 0 }, { scaleX: d.percent / 100, duration: count, ease: "power3.out" }, t.ready);
    }
  };

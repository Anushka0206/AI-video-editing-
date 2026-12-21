T.phone_comments = (box, s) => {
  const ground = el("ground", box);
  if (s.from_flood) tl.fromTo(ground, { backgroundColor: B.accent }, { backgroundColor: B.paper, duration: .4, ease: "power2.inOut" }, s.start);
  const phone = el("phone", box);
  el("notch", phone);
  tl.fromTo(phone, { y: 260, scale: .86, opacity: 0, filter: "blur(16px)" }, { y: 0, scale: 1, opacity: 1, filter: "blur(0px)", duration: .55, ease: "expo.out" }, s.start + .02);
  // grey placeholder comments: no invented text
  [250, 180, 290, 210].forEach((w, i) => {
    const row = el("row", phone);
    row.style.top = 90 + i * 162 + "px";
    row.innerHTML = `<i></i><b class="name"></b><b style="top:76px;width:${w}px"></b>`;
    tl.fromTo(row, { y: 130, scale: .9, opacity: 0 }, { y: 0, scale: 1, opacity: 1, duration: .42, ease: "power4.out" }, s.feed_at + i * .2);
  });
  s.groups.forEach(g => type(box, g, s.band));
  // the quoted comment leaves the phone
  const at = Math.max(s.start + .45, s.card[0].start - .16), card = el("card", box);
  card.innerHTML = '<div class="head"><svg viewBox="0 0 76 76"><circle cx="38" cy="38" r="38" fill="var(--ink)"/><circle cx="38" cy="30" r="12" fill="var(--accent)"/><path d="M15 62c3-14 12-20 23-20s20 6 23 20" fill="var(--accent)"/></svg><b></b></div>';
  const text = el("text", card);
  text.style.fontSize = s.card_px + "px";
  tl.to(phone, { scale: .94, opacity: .32, filter: "blur(7px)", duration: .4, ease: "power2.inOut" }, at);
  tl.fromTo(card, { scale: .45, y: 150, opacity: 0 }, { scale: 1, y: 0, opacity: 1, duration: .5, ease: "back.out(1.25)" }, at);
  s.card.forEach(w => { const e = el("", text, w.text, "span"); tl.fromTo(e, { opacity: .16 }, { opacity: 1, duration: .1, ease: "none" }, w.start); });
};

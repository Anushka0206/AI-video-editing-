  T.scenes = function () {
    for (const scene of P.scenes) {
      const host = document.getElementById("scene-" + scene.id);
      const [x, y, right, bottom] = scene.box;
      host.style.cssText = `left:${x}px;top:${y}px;width:${right - x}px;height:${bottom - y}px`;
      const shell = el("scene-paint " + scene.template, host);
      const start = scene.start_frame / P.fps;
      const end = scene.end_frame / P.fps;
      const entry = scene.entry_frames / P.fps;
      const exit = scene.exit_frames / P.fps;
      const fullyOpen = "inset(0% 0% 0% 0%)";
      if (entry) {
        gsap.set(shell, {clipPath: "inset(0% 100% 0% 0%)"});
        tl.to(shell, {clipPath: fullyOpen, duration: entry, ease: "none"}, start);
      }
      if (exit) {
        tl.fromTo(shell, {clipPath: fullyOpen},
          {clipPath: "inset(0% 0% 0% 100%)", duration: exit, ease: "none", immediateRender: false}, end - exit);
      }

      const art = el("scene-art", shell);
      art.setAttribute("aria-hidden", "true");
      if (scene.template === "comment_mockup") {
        const message = el("comment-symbol", art);
        for (let n = 0; n < 3; n++) el("comment-dot", message);
        tl.fromTo(message, {scale: .84, opacity: 0}, {scale: 1, opacity: 1, duration: .24, ease: "power3.out"}, start);
      } else {
        el("mirror-horizon", art);
        const mirror = el("mirror-frame", art);
        const reflection = el("mirror-glass", mirror);
        el("mirror-sheen", reflection);
        el("mirror-shoulders", reflection);
        el("mirror-head", reflection);
        tl.fromTo(mirror, {y: 26, scale: .92, opacity: 0},
          {y: 0, scale: 1, opacity: 1, duration: .42, ease: "power3.out"}, start + entry * .55);
        tl.fromTo(reflection.querySelector(".mirror-sheen"), {xPercent: -105}, {xPercent: 125,
          duration: .64, ease: "power2.inOut"}, start + .20);
      }
      const [left, top, r, b] = scene.content_box;
      const copy = el("scene-copy", shell);
      copy.style.cssText = `left:${left - x}px;top:${top - y}px;width:${r - left}px;height:${b - top}px;font-size:${scene.font_px}px`;
      for (const line of scene.lines) {
        const row = el("scene-row", copy);
        for (const word of line) {
          const span = el("scene-word", row, word.text);
          const at = Math.min(end, Math.max(start + entry, Math.ceil(word.start * P.fps - 1e-6) / P.fps));
          if (at < end) {
            tl.fromTo(span, {opacity: 0, yPercent: 13}, {opacity: 1, yPercent: 0,
              duration: Math.min(.12, end - at), ease: "power2.out", immediateRender: false}, at);
          }
        }
      }
    }
  };

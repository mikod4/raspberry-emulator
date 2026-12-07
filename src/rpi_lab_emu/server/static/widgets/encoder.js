// Rotary encoder knob: drag in a circle, mouse wheel, arrow keys.
EMU.widget("encoder", function (dev, ctx) {
  const g = ctx.el("g", {tabindex: 0, role: "slider", "aria-label": `${dev.title} - arrow keys turn it`,
                         "aria-valuenow": 0, "aria-valuemin": -100000, "aria-valuemax": 100000,
                         "aria-valuetext": "0 detents", style: "cursor:grab"}, ctx.g);
  ctx.el("circle", {cx: 0, cy: 0, r: 30, fill: "#4b5563"}, g);
  ctx.el("circle", {cx: 0, cy: 0, r: 24, fill: "#9ca3af"}, g);
  const mark = ctx.el("line", {x1: 0, y1: 0, x2: 0, y2: -22, stroke: "#111", "stroke-width": 4, "stroke-linecap": "round"}, g);
  const count = ctx.el("text", {x: 50, y: 4, "font-size": 11, fill: "#e5e7eb"}, ctx.g);
  count.textContent = "0";
  let dragAng = null, acc = 0, perRev = dev.params.detents_per_rev || 20;
  const svg = document.getElementById("svg");
  function ang(e) {
    const r = svg.getBoundingClientRect(), s = 780 / r.width;
    return Math.atan2((e.clientY - r.top) * s - dev.gui.y, (e.clientX - r.left) * s - dev.gui.x) * 180 / Math.PI;
  }
  let lastStep = 0;
  function step(n) {
    // edge spacing follows the turning speed: ms between detents / 4 edges (0.5 - 20 ms)
    const now = performance.now(), dt = lastStep ? now - lastStep : 40;
    lastStep = now;
    ctx.send("rotate", {detents: n, interval_ms: Math.max(0.5, Math.min(20, dt / 4))});
  }
  g.addEventListener("pointerdown", (e) => { g.setPointerCapture(e.pointerId); dragAng = ang(e); acc = 0; lastStep = 0; });
  g.addEventListener("pointermove", (e) => {
    if (dragAng === null) return;
    let a = ang(e), d = a - dragAng; if (d > 180) d -= 360; if (d < -180) d += 360; dragAng = a; acc += d;
    const stepDeg = 360 / perRev;
    while (acc >= stepDeg) { step(1); acc -= stepDeg; }
    while (acc <= -stepDeg) { step(-1); acc += stepDeg; }
  });
  const endDrag = () => { dragAng = null; };
  g.addEventListener("pointerup", endDrag);
  g.addEventListener("pointercancel", endDrag);
  g.addEventListener("lostpointercapture", endDrag);
  // wheel: one notch (~100 px, or 3 lines) = one detent; trackpads send many small deltas
  let wheelAcc = 0;
  g.addEventListener("wheel", (e) => {
    e.preventDefault();
    wheelAcc += e.deltaY * (e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 400 : 1);
    let n = 0;
    while (wheelAcc <= -100) { n++; wheelAcc += 100; }
    while (wheelAcc >= 100) { n--; wheelAcc -= 100; }
    if (n) ctx.send("rotate", {detents: n});
  }, {passive: false});
  ctx.key("ArrowRight", () => ctx.send("rotate", {detents: 1}), null, "← / → = " + dev.title);
  ctx.key("ArrowLeft", () => ctx.send("rotate", {detents: -1}));
  return {
    update(s) {
      perRev = s.detents_per_rev; mark.setAttribute("transform", `rotate(${s.angle})`);
      count.textContent = s.detents; g.setAttribute("aria-valuenow", s.detents);
      g.setAttribute("aria-valuetext", `${s.detents} detents`);
    },
  };
});

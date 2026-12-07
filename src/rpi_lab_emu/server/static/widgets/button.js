// Momentary push button on the front wall. Params: color, key.
EMU.widget("button", function (dev, ctx) {
  const color = dev.params.color || "#9ca3af";
  const g = ctx.el("g", {tabindex: 0, role: "button", "aria-label": `${dev.title}` + (dev.params.key ? ` (key ${dev.params.key.toUpperCase()})` : ""), "aria-pressed": "false", style: "cursor:pointer"}, ctx.g);
  ctx.el("circle", {cx: 0, cy: 0, r: 24, fill: "#111", stroke: color, "stroke-opacity": 0.5, "stroke-width": 3}, g);
  const cap = ctx.el("circle", {cx: 0, cy: 0, r: 18, fill: color}, g);
  let latched = false, downAt = 0, releaseTimer = null, holding = false;
  const MIN_PRESS_MS = 150;   // a mouse click is shorter than a typical debounce time; a finger is not
  const latch = () => document.getElementById("latch") && document.getElementById("latch").checked;
  function down() {
    clearTimeout(releaseTimer); releaseTimer = null;       // a fast second press cancels the pending release
    if (latch()) { latched = !latched; ctx.send(latched ? "press" : "release"); }
    else { downAt = performance.now(); holding = true; ctx.send("press"); }
  }
  function up() {
    if (latch() || !holding) return;
    holding = false;
    const wait = MIN_PRESS_MS - (performance.now() - downAt);
    if (wait > 0) releaseTimer = setTimeout(() => { releaseTimer = null; ctx.send("release"); }, wait);
    else ctx.send("release");
  }
  document.addEventListener("change", (e) => {
    // switching latch mode releases whatever is held, so no button stays stuck
    if (e.target && e.target.id === "latch") { latched = false; holding = false; ctx.send("release"); }
  });
  g.addEventListener("pointerdown", (e) => { g.setPointerCapture(e.pointerId); down(); });
  g.addEventListener("pointerup", up);
  g.addEventListener("pointercancel", up);
  g.addEventListener("lostpointercapture", up);
  g.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); down(); } });
  g.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") up(); });
  if (dev.params.key) ctx.key(dev.params.key, down, up, `${dev.params.key.toUpperCase()} = ${dev.title}`);
  // one shared "latch" checkbox for all buttons
  if (!document.getElementById("latch")) {
    const l = document.createElement("label"); l.innerHTML = '<input type="checkbox" id="latch"> Latch buttons (click toggles, to hold several)';
    document.getElementById("module-controls").prepend(l);
  }
  return {
    update(s) { cap.setAttribute("r", s.pressed ? 15 : 18); g.setAttribute("aria-pressed", s.pressed); },
  };
});

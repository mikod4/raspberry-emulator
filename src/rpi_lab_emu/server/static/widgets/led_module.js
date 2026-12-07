// LED module: one LED per channel (GPIO or supply rail).
EMU.widget("led_module", function (dev, ctx) {
  const n = dev.params.channels.length, w = Math.max(120, 46 * n + 24);
  ctx.el("rect", {x: 0, y: 0, width: w, height: 78, rx: 4, fill: "#1e3a8a"}, ctx.g);
  ctx.el("text", {x: w / 2, y: 72, "text-anchor": "middle", "font-size": 10, fill: "#bfdbfe"}, ctx.g).textContent = dev.title;
  const leds = dev.params.channels.map((ch, i) => {
    const cx = 35 + i * 46;
    const glow = ctx.el("circle", {cx, cy: 28, r: 26, fill: "url(#glow)", opacity: 0}, ctx.g);
    ctx.el("circle", {cx, cy: 28, r: 11, fill: "#1e293b", stroke: "#93c5fd", "stroke-width": 1}, ctx.g);
    const lens = ctx.el("circle", {cx, cy: 28, r: 9, fill: "#1e3a8a"}, ctx.g);
    ctx.el("title", {}, lens).textContent = `LED${i + 1}: ` + (typeof ch === "number" ? "GPIO" + ch : ch);
    ctx.el("text", {x: cx, y: 56, "text-anchor": "middle", "font-size": 10, fill: "#dbeafe"}, ctx.g).textContent = "LED" + (i + 1);
    return {glow, lens};
  });
  const gamma = (d) => Math.pow(Math.max(0, Math.min(1, d)), 1 / 2.2);   // perceived brightness of PWM
  return {
    update(s) {
      s.leds.forEach((l, i) => {
        const b = (l.freq !== null && l.freq < 50) ? l.level : gamma(l.duty);   // slow PWM blinks for real
        leds[i].glow.setAttribute("opacity", b);
        leds[i].lens.setAttribute("fill", b > 0.02 ? `rgb(${80 + 140 * b},${140 + 100 * b},255)` : "#1e3a8a");
      });
    },
  };
});

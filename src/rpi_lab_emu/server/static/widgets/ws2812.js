// WS2812 stick: count square LEDs with a glow.
EMU.widget("ws2812", function (dev, ctx) {
  const n = dev.params.count;
  ctx.el("text", {x: 20, y: 0, "text-anchor": "middle", "font-size": 9, fill: "#374151"}, ctx.g).textContent = `WS2812 x${n}`;
  ctx.el("rect", {x: 0, y: 6, width: 40, height: 32 * n + 14, rx: 3, fill: "#111827"}, ctx.g);
  const px = [];
  for (let i = 0; i < n; i++) {
    const y = 18 + i * 32;
    const glow = ctx.el("circle", {cx: 20, cy: y + 11, r: 22, fill: "#000", opacity: 0, filter: "url(#blur)"}, ctx.g);
    ctx.el("rect", {x: 9, y, width: 22, height: 22, rx: 2, fill: "#f5f5f5"}, ctx.g);
    const die = ctx.el("rect", {x: 13, y: y + 4, width: 14, height: 14, rx: 2, fill: "#222"}, ctx.g);
    px.push({glow, die});
  }
  return {
    update(s) {
      s.pixels.forEach((p, i) => {
        if (!px[i]) return;
        const m = Math.max(p[0], p[1], p[2]);
        px[i].die.setAttribute("fill", m ? `rgb(${p.map(v => Math.round(255 * Math.pow(v / 255, 0.5))).join(",")})` : "#222");
        px[i].glow.setAttribute("fill", `rgb(${p.join(",")})`); px[i].glow.setAttribute("opacity", Math.min(1, m / 160));
      });
    },
  };
});

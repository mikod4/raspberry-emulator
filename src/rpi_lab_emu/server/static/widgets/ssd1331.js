// SSD1331 OLED: receives binary RGB888 frames (96x64).
EMU.widget("ssd1331", function (dev, ctx) {
  ctx.el("rect", {x: 0, y: 0, width: 200, height: 150, rx: 6, fill: "#0b3d2e"}, ctx.g);
  ctx.el("rect", {x: 11, y: 15, width: 178, height: 122, rx: 3, fill: "#050505"}, ctx.g);
  ctx.el("text", {x: 100, y: 10, "text-anchor": "middle", "font-size": 9, fill: "#a7f3d0"}, ctx.g).textContent = dev.title;
  ctx.el("rect", {x: 70, y: 152, width: 60, height: 14, rx: 2, fill: "#4b5563"}, ctx.g);
  ctx.el("text", {x: 100, y: 163, "text-anchor": "middle", "font-size": 8, fill: "#e5e7eb"}, ctx.g).textContent = "LD1117 3V3";
  const fo = ctx.el("foreignObject", {x: 14, y: 20, width: 172, height: 113}, ctx.g);
  const canvas = document.createElement("canvas"); canvas.width = 384; canvas.height = 256;
  canvas.style.cssText = "width:172px;height:113px;image-rendering:pixelated;display:block";
  canvas.setAttribute("aria-label", "OLED display 96 by 64");
  fo.appendChild(canvas);
  const c = canvas.getContext("2d");
  const off = document.createElement("canvas"); off.width = 96; off.height = 64;
  const oc = off.getContext("2d"), img = oc.createImageData(96, 64);
  const grid = document.createElement("canvas"); grid.width = 384; grid.height = 256;
  const gc = grid.getContext("2d"); gc.fillStyle = "rgba(0,0,0,0.55)";
  for (let x = 0; x <= 96; x++) gc.fillRect(x * 4 - 0.5, 0, 1, 256);
  for (let y = 0; y <= 64; y++) gc.fillRect(0, y * 4 - 0.5, 384, 1);
  const save = ctx.headerButton("Save OLED PNG", () => { location.href = `/api/device/${dev.name}.png`; });
  save.title = "Download the current display as a PNG";
  return {
    frame(buf) {
      const d = img.data;
      for (let i = 0, j = 0; i < 96 * 64 * 3; i += 3, j += 4) { d[j] = buf[i]; d[j + 1] = buf[i + 1]; d[j + 2] = buf[i + 2]; d[j + 3] = 255; }
      oc.putImageData(img, 0, 0);
      c.imageSmoothingEnabled = false;
      c.drawImage(off, 0, 0, 384, 256);
      if (EMU.pixelGrid()) c.drawImage(grid, 0, 0);
    },
  };
});

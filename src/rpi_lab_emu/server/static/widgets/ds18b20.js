// DS18B20 (TO-92) + "Sensors" panel.
EMU.widget("ds18b20", function (dev, ctx) {
  ctx.el("path", {d: "M0 6 h24 v26 a12 12 0 0 1 -24 0 z", fill: "#111"}, ctx.g);
  for (const x of [6, 12, 18]) ctx.el("line", {x1: x, y1: 44, x2: x, y2: 62, stroke: "#999"}, ctx.g);
  const label = ctx.el("text", {x: 12, y: 0, "text-anchor": "middle", "font-size": 9, fill: "#374151"}, ctx.g);
  const box = ctx.panel("Sensors");
  const id = document.createElement("div"); id.className = "hint"; box.appendChild(id);
  const row1 = document.createElement("div"); row1.className = "row";
  row1.innerHTML = `<label for="${dev.name}-t">Temperature °C</label><input type="range" min="-55" max="125" step="0.0625" aria-label="${dev.title} temperature slider"><input type="number" id="${dev.name}-t" aria-label="${dev.title} temperature °C" min="-55" max="125" step="0.0625" style="width:80px">`;
  const [r, n] = row1.querySelectorAll("input");
  r.addEventListener("input", () => { n.value = r.value; ctx.send("set", {temperature: +r.value}); });
  n.addEventListener("change", () => { r.value = n.value; ctx.send("set", {temperature: +n.value}); });
  const row2 = document.createElement("div"); row2.className = "row";
  row2.innerHTML = `<label for="${dev.name}-res">Resolution</label><select id="${dev.name}-res"><option>9</option><option>10</option><option>11</option><option>12</option></select><span class="hint">sensor body: <span></span> °C</span>`;
  const res = row2.querySelector("select"), body = row2.querySelector("span span");
  res.onchange = () => ctx.send("set", {resolution: +res.value});
  const row3 = document.createElement("div"); row3.className = "row";
  row3.innerHTML = '<label><input type="checkbox" data-k="pinch"> Pinch sensor (heats to 33 °C, τ≈10 s)</label><label><input type="checkbox" data-k="absent"> Fault: missing</label><label><input type="checkbox" data-k="crc_error"> Fault: CRC error</label>';
  const checks = {};
  row3.querySelectorAll("input").forEach(c => { checks[c.dataset.k] = c; c.onchange = () => ctx.send("set", {[c.dataset.k]: c.checked}); });
  box.append(row1, row2, row3);
  return {
    update(s) {
      label.textContent = s.absent ? "missing" : `${s.sensor.toFixed(2)}°C`;
      id.textContent = `1-Wire: /sys/bus/w1/devices/${s.id}`;
      if (document.activeElement !== r && document.activeElement !== n) { r.value = s.temperature; n.value = s.temperature; }
      if (document.activeElement !== res) res.value = s.resolution;
      body.textContent = s.sensor.toFixed(2);
      for (const k in checks) if (document.activeElement !== checks[k]) checks[k].checked = s[k];
    },
  };
});

// BME280: chip drawing + "Sensors" panel with sliders, drift, breath, fault.
EMU.widget("bme280", function (dev, ctx) {
  ctx.el("rect", {x: 0, y: 0, width: 56, height: 56, rx: 3, fill: "#6d28d9"}, ctx.g);
  ctx.el("rect", {x: 20, y: 20, width: 14, height: 14, fill: "#d1d5db"}, ctx.g);
  ctx.el("text", {x: 28, y: 50, "text-anchor": "middle", "font-size": 8, fill: "#ede9fe"}, ctx.g).textContent = "BME280";
  const label = ctx.el("text", {x: 28, y: -6, "text-anchor": "middle", "font-size": 9, fill: "#374151"}, ctx.g);
  const box = ctx.panel("Sensors");
  const addr = document.createElement("div"); addr.className = "hint"; box.appendChild(addr);
  const sliders = {};
  for (const [k, lab, min, max, step] of [["temperature", "Temperature °C", -40, 85, 0.1],
      ["pressure", "Pressure hPa", 300, 1100, 0.01], ["humidity", "Humidity %RH", 0, 100, 0.1]]) {
    const row = document.createElement("div"); row.className = "row";
    const id = `${dev.name}-${k}`;
    row.innerHTML = `<label for="${id}">${lab}</label><input type="range" min="${min}" max="${max}" step="${step}" aria-label="${dev.title} ${lab} slider"><input type="number" id="${id}" aria-label="${dev.title} ${lab}" min="${min}" max="${max}" step="${step}" style="width:80px">`;
    const [r, n] = row.querySelectorAll("input");
    r.addEventListener("input", () => { n.value = r.value; ctx.send("set", {[k]: +r.value}); });
    n.addEventListener("change", () => { r.value = n.value; ctx.send("set", {[k]: +n.value}); });
    sliders[k] = [r, n]; box.appendChild(row);
  }
  const row = document.createElement("div"); row.className = "row";
  row.innerHTML = '<label><input type="checkbox" data-k="drift"> Drift (slow random walk)</label><button>Breathe on sensor</button><label><input type="checkbox" data-k="absent"> Fault: not responding</label>';
  row.querySelector("button").onclick = () => ctx.send("set", {breathe: true});
  const checks = {};
  row.querySelectorAll("input").forEach(c => { checks[c.dataset.k] = c; c.onchange = () => ctx.send("set", {[c.dataset.k]: c.checked}); });
  box.appendChild(row);
  return {
    update(s) {
      label.textContent = s.absent ? "no reply" : `${s.temperature.toFixed(1)}°C ${s.pressure.toFixed(1)}hPa ${s.humidity.toFixed(0)}%`;
      addr.textContent = `I²C bus 1, address 0x${s.address.toString(16)}`;
      for (const k in sliders) { const [r, n] = sliders[k]; if (document.activeElement !== r && document.activeElement !== n) { r.value = s[k]; n.value = +s[k].toFixed(3); } }
      for (const k in checks) if (document.activeElement !== checks[k]) checks[k].checked = s[k];
    },
  };
});

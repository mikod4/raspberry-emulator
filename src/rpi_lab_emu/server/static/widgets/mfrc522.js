// RFID-RC522: reader drawing (drop zone) + "RFID" panel: card wallet and memory editor.
EMU.widget("mfrc522", function (dev, ctx) {
  const g = ctx.el("g", {tabindex: 0, role: "button", "aria-label": `${dev.title} - drop a card here, Enter removes it`}, ctx.g);
  ctx.el("rect", {x: 0, y: 0, width: 100, height: 400, rx: 6, fill: "#1e3a8a"}, g);
  ctx.el("rect", {x: 12, y: 30, width: 76, height: 250, rx: 12, fill: "none", stroke: "#fbbf24", "stroke-width": 3}, g);
  ctx.el("rect", {x: 20, y: 38, width: 60, height: 234, rx: 9, fill: "none", stroke: "#fbbf24", "stroke-width": 2}, g);
  ctx.el("text", {x: 50, y: 305, "text-anchor": "middle", "font-size": 10, fill: "#dbeafe"}, g).textContent = "RFID-RC522";
  ctx.el("text", {x: 50, y: 320, "text-anchor": "middle", "font-size": 9, fill: "#93c5fd"}, g).textContent = "MFRC522";
  const inField = ctx.el("g", {}, g);
  const hint = ctx.el("text", {x: 50, y: 160, "text-anchor": "middle", "font-size": 10, fill: "#bfdbfe"}, g); hint.textContent = "drop card";
  g.addEventListener("dragover", (e) => e.preventDefault());
  g.addEventListener("drop", (e) => { e.preventDefault(); const id = e.dataTransfer.getData("text/plain"); if (id) ctx.send("place", {card: id}); });
  g.addEventListener("keydown", (e) => { if (e.key === "Enter") ctx.send("remove"); });

  const box = ctx.panel("RFID");
  box.insertAdjacentHTML("beforeend", '<div class="hint">Drag a card onto the reader, or use Hold / Tap.</div><div class="cardlist"></div>' +
    '<div class="row"><label>New card UID (hex, empty = random) <input type="text" class="newuid" size="16" placeholder="e.g. 1A2B3C4D"></label>' +
    '<button data-a="classic1k">+ Classic 1K</button><button data-a="ntag213">+ NTAG213</button><button data-a="remove">Remove card from reader</button></div>' +
    '<fieldset hidden><legend></legend><div class="row"><label>Name <input type="text"></label><button data-e="rename">Rename</button><button data-e="reset">Factory reset card</button><button data-e="delete">Delete card</button></div><div class="mem" style="font:11px ui-monospace,monospace;max-height:340px;overflow:auto"></div><div class="hint access"></div></fieldset>');
  const list = box.querySelector(".cardlist"), editor = box.querySelector("fieldset");
  box.querySelectorAll("[data-a]").forEach(b => b.onclick = () => {
    if (b.dataset.a === "remove") { ctx.send("remove"); return; }
    const uidIn = box.querySelector(".newuid"), uid = uidIn.value.replace(/[\s:]/g, "");
    const need = b.dataset.a === "classic1k" ? 8 : 14;
    if (uid && (!/^[0-9a-fA-F]+$/.test(uid) || uid.length !== need)) {
      EMU.toast(`A ${b.dataset.a === "classic1k" ? "Classic 1K" : "NTAG213"} UID is ${need / 2} bytes (${need} hex digits)`);
      return;
    }
    ctx.send("card_add", Object.assign({kind: b.dataset.a}, uid ? {uid} : {}));
    uidIn.value = "";
  });
  let selected = null;
  editor.querySelector("[data-e=rename]").onclick = () => {
    const name = editor.querySelector("input").value.trim();
    if (!name) { EMU.toast("The card name cannot be empty"); return; }
    ctx.send("card_rename", {card: selected, name});
  };
  editor.querySelector("[data-e=reset]").onclick = () => ctx.send("card_reset", {card: selected});
  editor.querySelector("[data-e=delete]").onclick = () => { if (confirm("Delete this card?")) { ctx.send("card_remove", {card: selected}); editor.hidden = true; } };

  function showCard(c) {
    selected = c.id; editor.hidden = false;
    editor.querySelector("legend").textContent = `Memory: ${c.name} (${c.kind}, UID ${c.uid})`;
    editor.querySelector("input").value = c.name;
    const classic = c.kind === "classic1k", size = classic ? 16 : 4, n = c.memory.length / 2 / size;
    const t = document.createElement("table");
    for (let b = 0; b < n; b++) {
      const tr = document.createElement("tr");
      if (classic && b % 4 === 3) tr.style.background = "#fde68a55";
      const hex = c.memory.slice(b * size * 2, (b + 1) * size * 2).match(/../g).join(" ");
      const label = classic ? `S${Math.floor(b / 4)} B${b}${b % 4 === 3 ? " trailer" : ""}` : `page ${b}`;
      tr.innerHTML = `<td>${label}</td><td><input aria-label="${label}" style="width:100%;font:11px ui-monospace,monospace"></td>`;
      const inp = tr.querySelector("input"); inp.value = hex;
      inp.onchange = () => {
        const clean = inp.value.replace(/\s+/g, "");
        const bad = !/^[0-9a-fA-F]*$/.test(clean) ? "only hex digits 0-9 a-f" :
          clean.length !== size * 2 ? `exactly ${size} bytes (${size * 2} hex digits), got ${clean.length / 2}` : "";
        if (bad) {
          inp.classList.add("invalid"); inp.title = bad;
          EMU.toast(`${label}: ${bad} - not written, the card still holds: ${hex}`);
          inp.value = hex; setTimeout(() => inp.classList.remove("invalid"), 2500);
          return;
        }
        inp.classList.remove("invalid"); inp.title = "";
        ctx.send("card_write_block", {card: c.id, block: b, hex: clean});
      };
      t.appendChild(tr);
    }
    const mem = editor.querySelector(".mem"); mem.innerHTML = ""; mem.appendChild(t);
    editor.querySelector(".access").innerHTML = "";
    if (classic) c.access.forEach((a, s) => { const d = document.createElement("div"); d.textContent = `Sector ${s}: ${a.join("; ")}`; editor.querySelector(".access").appendChild(d); });
    else editor.querySelector(".access").textContent = "NTAG213: 45 pages x 4 bytes, no authentication.";
  }
  let key = "";
  return {
    update(s) {
      const k = JSON.stringify([s.cards, s.in_field]); if (k === key) return; key = k;
      list.innerHTML = "";
      for (const c of s.cards) {
        const here = s.in_field.includes(c.id);
        const it = document.createElement("div"); it.className = "item" + (here ? " infield" : ""); it.draggable = true;
        it.ondragstart = (e) => e.dataTransfer.setData("text/plain", c.id);
        it.innerHTML = '<span class="name"></span><span class="uid"></span>';
        it.querySelector(".name").textContent = c.name; it.querySelector(".uid").textContent = c.uid;
        const mk = (txt, fn) => {
          const b = document.createElement("button"); b.textContent = txt; b.onclick = fn;
          b.setAttribute("aria-label", `${txt}: ${c.name}`); it.appendChild(b);
        };
        if (here) mk("Remove", () => ctx.send("remove", {card: c.id})); else mk("Hold on reader", () => ctx.send("place", {card: c.id}));
        mk("Tap", () => ctx.send("place", {card: c.id, tap: true}));
        mk("Edit", () => ctx.send("card_get", {card: c.id}));
        list.appendChild(it);
      }
      inField.innerHTML = "";
      s.in_field.forEach((id, i) => {
        const c = s.cards.find(x => x.id === id); if (!c) return;
        ctx.el("rect", {x: 14 - i * 6, y: 80 + i * 10, width: 72, height: 110, rx: 6, fill: c.kind === "ntag213" ? "#f8fafc" : "#e0f2fe", stroke: "#0ea5e9", "stroke-width": 2, opacity: 0.95}, inField);
        ctx.el("text", {x: 50 - i * 6, y: 140 + i * 10, "text-anchor": "middle", "font-size": 9, fill: "#0f172a"}, inField).textContent = c.uid;
      });
      hint.setAttribute("opacity", s.in_field.length ? 0 : 1);
    },
    reply(m) { if (m.card) showCard(m.card); },
  };
});

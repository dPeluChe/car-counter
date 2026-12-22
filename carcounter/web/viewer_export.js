// Exporta la vista actual cuadro por cuadro: el video queda fluido aunque la máquina vaya lenta.
const OUT = {w: 1920, h: 1080, fps: 30};

function drawBanner(c, w, h) {
  const now = V.scene.vehicles.filter(v => trip(v) && inGroup(v)), f = V.frame, byExit = V.paint === "destination";
  const passed = t => byExit ? t.destination && t.out <= f : t.in <= f, side = t => streetOf(byExit ? t.destination : t.origin);
  const done = now.filter(v => passed(trip(v))), streets = Object.keys(V.scene.streets).sort((a, b) => a - b);
  c.textBaseline = "middle"; c.textAlign = "left";
  c.fillStyle = "#12161ae6"; c.fillRect(0, 0, w, 84);
  c.fillStyle = "#eef1f3"; c.font = "700 36px system-ui"; c.fillText(projectOf(ref).name, 32, 43);
  c.textAlign = "right"; c.font = "600 30px system-ui"; c.fillText(frameClock(Math.round(f), V.scene.fps).split(".")[0], w - 32, 43);
  const rows = V.paint === "group" ? [] : streets, high = 74 + rows.length * 38, top = h - high - 32;
  c.textAlign = "left"; c.fillStyle = "#12161ae6"; c.beginPath(); c.roundRect(32, top, 520, high, 10); c.fill();
  c.fillStyle = "#eef1f3"; c.font = "700 26px system-ui"; c.fillText(byExit ? "Vehículos que salieron" : "Vehículos que entraron", 54, top + 36);
  c.textAlign = "right"; c.fillText(done.length, 530, top + 36);
  rows.forEach((n, i) => {
    const y = top + 80 + i * 38;
    c.fillStyle = color(n); c.beginPath(); c.arc(66, y, 11, 0, 7); c.fill();
    c.fillStyle = "#eef1f3"; c.font = "22px system-ui"; c.textAlign = "left"; c.fillText(`${byExit ? "D" : "O"}${n}  ${streetName(n)}`, 90, y, 370);
    c.textAlign = "right"; c.fillText(done.filter(v => side(trip(v)) === n).length, 530, y);
  });
  const note = "Conteo automático, sin corregir por una persona" + ((V.back === "map" || V.solid) && V.paths ? "  ·  © OpenStreetMap" : "");
  c.font = "18px system-ui"; const wide = c.measureText(note).width + 28;
  c.fillStyle = "#12161ae6"; c.fillRect(w - wide, h - 36, wide, 36); c.fillStyle = "#dfe5ea"; c.fillText(note, w - 14, h - 17);
}

function drawOut(c, frame, view) {
  const keep = {frame: V.frame, z: V.z, ox: V.ox, oy: V.oy}, screen = ctx;
  Object.assign(V, {frame, ...view}); ctx = c;
  try {
    if (V.solid) c.drawImage(V.solid.render3d(OUT.w, OUT.h, 1), 0, 0); else render(OUT.w, OUT.h, 1);
    c.setTransform(1, 0, 0, 1, 0, 0); drawBanner(c, OUT.w, OUT.h);
  }
  finally { ctx = screen; Object.assign(V, keep); }
}

async function exportVideo() {
  const speed = +$("exportSpeed").value, board = $("board").getBoundingClientRect(), grow = Math.min(OUT.w / board.width, (OUT.h - 84) / board.height);
  const view = {z: V.z * grow, ox: OUT.w / 2 - (board.width / 2 - V.ox) * grow, oy: OUT.h / 2 + 42 - (board.height / 2 - V.oy) * grow};
  const paper = Object.assign(document.createElement("canvas"), {width: OUT.w, height: OUT.h}), c = paper.getContext("2d");
  const step = V.scene.fps * speed / OUT.fps, total = Math.ceil(V.scene.frames / step), where = {ref: flight.ref, run};
  V.exporting = true; V.playing = false; tick();
  $("export").textContent = "Cancelar";
  try {
    await sendJson("/api/export", {...where, action: "start"});
    for (let i = 0; i < total && V.exporting; i++) {
      drawOut(c, Math.min(1 + i * step, V.scene.frames), view);
      const image = await new Promise(done => paper.toBlob(done, "image/jpeg", .92));
      const sent = await fetch("/api/export-frame?n=" + i, {method: "POST", headers: {"Content-Type": "image/jpeg"}, body: image});
      if (!sent.ok) throw new Error((await sent.json()).error);
      if (i % 15 === 0) say(`Exportando el video: ${Math.floor(100 * i / total)} %. Deja esta página abierta.`);
    }
    if (!V.exporting) { await sendJson("/api/export", {...where, action: "cancel"}); return say("Exportación cancelada."); }
    say("Terminando el video...");
    const {path, name} = await sendJson("/api/export", {...where, action: "finish"});
    say(""); $("exported").replaceChildren(node("a", {href: "/api/exported" + query() + "&name=" + name, download: name, textContent: "Descargar " + name}), node("small", {className: "dim path", textContent: "Guardado en " + path}));
  } finally { V.solid?.forgetSize(); request(); V.exporting = false; $("export").textContent = "Exportar video"; }
}
$("export").onclick = guard(async () => { if (V.exporting) { V.exporting = false; return; } await exportVideo(); });

// Reporte del estudio: la página pone las dos imágenes y el servidor arma el HTML con los datos del análisis.
async function picture(name, paint) {
  const paper = Object.assign(document.createElement("canvas"), {width: OUT.w, height: OUT.h}), screen = ctx;
  const keep = Object.fromEntries(["frame", "z", "ox", "oy", "tilt", "step", "shown", "traced", "chosen", "cell", "paint", "back", "arrows", "follow", "solid"].map(k => [k, V[k]]));
  const all = V.scene.vehicles.filter(v => v.trip || (!v.parked && !inZone(v)));
  Object.assign(V, {step: 3, shown: all, traced: new Set(), chosen: null, cell: null, paint: "color", back: "photo", arrows: true, follow: false, solid: null, tilt: 0});
  ctx = paper.getContext("2d");
  try { paint(ctx); } finally { ctx = screen; Object.assign(V, keep); request(); }
  const image = await new Promise(done => paper.toBlob(done, "image/jpeg", .88));
  const sent = await fetch("/api/report-image?name=" + name, {method: "POST", headers: {"Content-Type": "image/jpeg"}, body: image});
  if (!sent.ok) throw new Error((await sent.json()).error);
}
// El momento con más vehículos que ya entraron y siguen a la vista
function busiestFrame() {
  let best = [0, 1];
  for (let f = 1; f <= V.scene.frames; f += 30) { const n = V.scene.vehicles.filter(v => v.trip && v.trip.in <= f && spot(v, f)).length; if (n > best[0]) best = [n, f]; }
  return best[1];
}
// A doble densidad, para que las etiquetas se lean en la hoja
function wholeSite() {
  const pts = V.scene.marks.flatMap(m => m.line), xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), m = 60;
  const x0 = Math.min(...xs) - m, x1 = Math.max(...xs) + m, y0 = Math.min(...ys) - m, y1 = Math.max(...ys) + m, w = OUT.w / 2, h = OUT.h / 2, z = Math.min(w / (x1 - x0), h / (y1 - y0));
  return {z, ox: w / 2 - z * (x0 + x1) / 2, oy: h / 2 - z * (y0 + y1) / 2};
}
$("report").onclick = guard(async () => {
  $("report").disabled = true; V.playing = false; tick(); say("Preparando el reporte...");
  try {
    let deep = null; try { deep = await openSolid(); } catch { /* sin 3D, la portada usa la vista de arriba */ }
    const frame = busiestFrame();
    await picture("portada", c => { V.frame = frame; if (deep) c.drawImage(deep.snapshot(OUT.w, OUT.h), 0, 0); else { Object.assign(V, wholeSite()); render(OUT.w, OUT.h, 2); } });
    await picture("recorridos", () => { Object.assign(V, wholeSite(), {frame: V.scene.frames + 1e6, shown: V.shown.filter(v => v.trip), cell: {from: null, to: null}}); render(OUT.w, OUT.h, 2); });
    const {name, path} = await sendJson("/api/report", {ref: flight.ref, run});
    say(""); $("reported").replaceChildren(node("a", {href: "/api/report" + query() + "&name=" + name, target: "_blank", textContent: "Ver reporte"}), node("small", {className: "dim path", textContent: "Guardado en " + path}));
  } finally { $("report").disabled = false; }
});

// Tiempos de traslado, velocidades y semáforos estimados. El cálculo vive en viewer_times.py.
const LIGHTS = {red: "#ff4b4b", green: "#38d65b", unknown: "#7d8790"};
let timesKey = "";
async function loadTimes() {
  const key = query() + JSON.stringify(V.place.georef?.matrix); if (key === timesKey) return;
  if (!timesKey.startsWith(query())) V.times = null;
  timesKey = key;
  try { const found = await sendJson("/api/times" + query()); if (key !== timesKey) return; V.times = found; } catch (e) { timesKey = ""; throw e; }
  drawTimes(); drawCard(); request();
}
const phaseAt = (code, frame) => V.times?.lights[code]?.find(([from, to]) => frame >= from && frame < to);
const lightOf = m => V.lights && V.step >= 3 && m.kind === "O" && V.times ? LIGHTS[phaseAt("O" + m.street, V.frame)?.[2] || "unknown"] : null;
const travelOf = v => V.times?.vehicles[v.id];
const lasted = seconds => { const s = Math.round(seconds); return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`; };

// Velocidad en este momento: lo avanzado en un segundo centrado
function speedNow(v) {
  const half = V.scene.fps / 2, a = spot(v, V.frame - half), b = spot(v, V.frame + half);
  return a && b ? Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) * (V.place.georef?.meters_per_pixel || firstScale()) * 3.6) : null;
}
function drawCard() {
  const v = V.chosen !== null && V.scene.vehicles.find(q => q.id === V.chosen), t = v && travelOf(v);
  if (!t) return $("card").replaceChildren();
  const now = speedNow(v), row = (name, value) => node("div", {}, node("span", {textContent: name}), node("b", {textContent: value}));
  $("card").replaceChildren(node("strong", {textContent: `Vehículo ${v.trip.number}: ${streetName(v.trip.from)}${fateName(v.trip)}`}),
    row("Tiempo de traslado", t.seconds === undefined ? "sin salida registrada" : lasted(t.seconds)), row("Detenido", lasted(t.stopped)),
    row("Velocidad ahora", now === null ? "fuera de vista" : `${now} km/h`), row("Promedio", `${t.average} km/h`), row("Mínima y máxima", `${t.min} y ${t.max} km/h`));
}

function groupTimes(by) {
  const groups = {};
  for (const v of V.scene.vehicles) {
    const t = v.trip && inGroup(v) && travelOf(v); if (!t || t.seconds === undefined) continue;
    const key = by === "pair" ? `O${v.trip.from} a D${v.trip.fate}` : by === "from" ? `O${v.trip.from}` : `D${v.trip.fate}`;
    (groups[key] ||= []).push({v, seconds: t.seconds});
  }
  return Object.entries(groups).sort(([a], [b]) => a.localeCompare(b)).map(([key, list]) => [key, list.sort((a, b) => a.seconds - b.seconds)]);
}
function showTrip(v) {
  if (V.traced.has(v.id)) V.traced.delete(v.id);
  trace(v); V.playing = false; V.frame = Math.max(1, v.trip.in); window.onTick();
  const t = travelOf(v); say(`Vehículo ${v.trip.number}: tardó ${lasted(t.seconds)}, detenido ${lasted(t.stopped)}, promedio ${t.average} km/h. Presiona Correr para verlo.`);
}
function drawTimes() {
  if (!V.times) return;
  const go = ({v, seconds}) => node("td", {}, node("button", {textContent: lasted(seconds), title: `Ver el vehículo ${v.trip.number}`, onclick: () => showTrip(v)}));
  const rows = groupTimes($("timesBy").value).map(([key, list]) => node("tr", {}, node("td", {textContent: key}), node("td", {textContent: list.length}), go(list[0]),
    node("td", {textContent: lasted(list.reduce((n, q) => n + q.seconds, 0) / list.length)}), list.length > 1 ? go(list.at(-1)) : node("td", {className: "none", textContent: "único"})));
  $("times").replaceChildren(rows.length ? node("table", {}, node("tr", {}, ...["Ruta", "Autos", "Mejor", "Promedio", "Peor"].map(textContent => node("th", {textContent}))), ...rows) : node("p", {className: "dim", textContent: "Ningún vehículo completó su recorrido."}));
  if (!V.times.from_map) $("times").append(node("p", {className: "dim", textContent: "Velocidades aproximadas por el tamaño de los autos: empata el mapa en Calles para afinarlas."}));
  const frames = V.scene.frames;
  $("phases").replaceChildren(...Object.entries(V.times.lights).map(([code, list]) => {
    const name = node("b", {textContent: code, title: streetName(code.slice(1))}), bar = node("div"); name.style.color = color(code.slice(1));
    for (const [from, to, state] of list) { const i = node("i", {title: `${{red: "Rojo", green: "Verde", unknown: "Sin datos"}[state]}: ${lasted((to - from) / V.scene.fps)}`}); i.style.cssText = `width:${100 * (to - from) / frames}%;background:${LIGHTS[state]}`; bar.append(i); }
    bar.append(node("u")); return node("div", {className: "phase"}, name, bar);
  }));
  moveTimes();
}
// Lo que cambia con el reloj: la marca en cada barra y la velocidad del vehículo elegido
let movedAt = 0;
function moveTimes() {
  const at = performance.now(); if (V.playing && at - movedAt < 200) return;
  movedAt = at;
  if (V.step === 4) document.querySelectorAll(".phase u").forEach(u => u.style.left = `${100 * V.frame / V.scene.frames}%`);
  if (V.step === 3) drawCard();
}
$("timesBy").onchange = drawTimes;
$("lights").onchange = e => { V.lights = e.target.checked; request(); };

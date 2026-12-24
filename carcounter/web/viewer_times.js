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
// Luz de una entrada ahora: estado y segundos que faltan. Sin ver el siguiente cambio no hay cuenta regresiva
const lightOf = m => V.lights && V.step >= 3 && m.kind === "O" && V.times ? lightAt("O" + m.street) : null;
function lightAt(code) {
  const list = V.times.lights[code] || [], i = list.findIndex(([from, to]) => V.frame >= from && V.frame < to), state = list[i]?.[2] || "unknown";
  return {state, tone: LIGHTS[state], left: list[i]?.[4] ? Math.ceil((list[i][1] - V.frame) / V.scene.fps) : null};
}
const changeText = ({state, left}) => state === "unknown" ? "Sin datos" : left === null ? `En ${NAMES[state].toLowerCase()}, sin ver el cambio` : `Cambia a ${state === "red" ? "verde" : "rojo"} en ${lasted(left)}`;
const NAMES = {red: "Rojo", green: "Verde", unknown: "Sin datos"};
// Duración de cada fase; si no se vio empezar o terminar, solo se sabe el mínimo
const phaseText = list => list.filter(([, , state]) => state !== "unknown")
  .map(([from, to, state, began, ended]) => `${NAMES[state]} ${began && ended ? "" : "más de "}${lasted((to - from) / V.scene.fps)}`).join(" · ") || "Sin autos suficientes";
const travelOf = v => V.times?.vehicles[v.id];
const lasted = seconds => { const s = Math.round(seconds); return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`; };

// Velocidad en este momento: lo avanzado en un segundo centrado
function speedNow(v) {
  const half = V.scene.fps / 2, a = spot(v, V.frame - half), b = spot(v, V.frame + half);
  return a && b ? Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) * (V.times?.meters_per_pixel || firstScale()) * 3.6) : null;
}
const nowText = v => { const now = speedNow(v); return now === null ? "fuera de vista" : `${now} km/h`; };
const chosenOne = () => V.scene && V.chosen !== null ? V.scene.vehicles.find(q => q.id === V.chosen) : null;
const endText = t => t.destination ? `D${t.fate} ${streetName(t.fate)}` : t.fate === "lost" ? "Requiere revisión manual" : "Sin salir al terminar el video";
// Ficha del vehículo elegido: fija al pie del panel, para verla también al bajar por los resultados
function drawCard() {
  const v = chosenOne(), t = v && travelOf(v), trip = v?.trip; $("card").hidden = !v || V.step < 3; if ($("card").hidden) return;
  const row = (name, value) => node("div", {}, node("span", {textContent: name}), node("b", {textContent: value}));
  const close = node("button", {textContent: "×", title: "Quitar este vehículo", onclick: () => trace(v)}), speed = row("Velocidad ahora", nowText(v)); close.setAttribute("aria-label", close.title); speed.id = "cardSpeed";
  $("card").replaceChildren(node("header", {}, trip ? `Vehículo ID ${trip.number}` : "Vehículo sin entrada registrada", close),
    ...(trip ? [row("Origen", `O${trip.from} ${streetName(trip.from)}`), row("Destino", endText(trip))] : []),
    ...(t ? [row("Tiempo de traslado", t.seconds === undefined ? "Sin salida registrada" : lasted(t.seconds)),
      row("Paradas en el recorrido", t.stops.length ? `${t.stops.length} (${t.stops.map(lasted).join(", ")})` : "Ninguna"), row("Espera antes de entrar", t.before ? lasted(t.before) : "Ninguna a la vista")] : []),
    speed, ...(t ? [row("Promedio", `${t.average} km/h`), row("Mínima y máxima", `${t.min} y ${t.max} km/h`)] : []), ...tagRow(v));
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
  V.traced.delete(v.id);
  trace(v); V.playing = false; V.frame = Math.max(1, v.trip?.in || v.start); window.onTick();
  say("Presiona Correr para ver su recorrido.");
}
// Solo se rehace si cambió algo que la afecta: el fondo, la vista o los estacionados no
let timesDrawn = [];
function drawTimes() {
  if (!V.times || V.step !== 4) return;
  const now = [V.times, JSON.stringify([V.kinds, V.place.streets, $("timesBy").value])]; if (now.every((x, i) => x === timesDrawn[i])) return;
  timesDrawn = now; drawTable(); drawPhases(); moveTimes(true);
}
function drawTable() {
  const go = ({v, seconds}) => node("td", {}, node("button", {textContent: lasted(seconds), title: `Ver el vehículo ${v.trip.number}`, onclick: () => showTrip(v)}));
  const rows = groupTimes($("timesBy").value).map(([key, list]) => node("tr", {}, node("td", {textContent: key}), node("td", {textContent: list.length}), go(list[0]),
    node("td", {textContent: lasted(list.reduce((n, q) => n + q.seconds, 0) / list.length)}), list.length > 1 ? go(list.at(-1)) : node("td", {className: "none", textContent: "único"})));
  $("times").replaceChildren(rows.length ? node("table", {}, node("tr", {}, ...["Ruta", "Autos", "Mejor", "Promedio", "Peor"].map(textContent => node("th", {textContent}))), ...rows) : node("p", {className: "dim", textContent: "Ningún vehículo completó su recorrido."}));
  if (!V.place.georef) $("times").append(node("p", {className: "dim", textContent: "Velocidades aproximadas por el tamaño de los autos: empata el mapa en Calles para afinarlas."}));
}
function drawPhases() {
  const frames = V.scene.frames;
  $("phases").replaceChildren(...Object.entries(V.times.lights).map(([code, list]) => {
    const name = node("b", {textContent: code, title: streetName(code.slice(1))}), bar = node("div"); name.style.color = color(code.slice(1));
    for (const [from, to, state] of list) { const i = node("i", {title: `${NAMES[state]}: ${lasted((to - from) / V.scene.fps)}`}); i.style.cssText = `width:${100 * (to - from) / frames}%;background:${LIGHTS[state]}`; bar.append(i); }
    bar.append(node("u")); const row = node("div", {className: "phase"}, name, bar, node("strong", {}), node("small", {textContent: phaseText(list)}));
    row.dataset.code = code; return row;
  }));
}
// Lo que cambia con el reloj: la marca en cada barra y la velocidad del vehículo elegido
let movedAt = 0;
function moveTimes(force) {
  const at = performance.now(); if (!force && V.playing && at - movedAt < 200) return;
  movedAt = at;
  if (V.step === 4) for (const row of document.querySelectorAll(".phase")) {
    const lit = lightAt(row.dataset.code), told = row.querySelector("strong");
    row.querySelector("u").style.left = `${100 * V.frame / V.scene.frames}%`; const text = changeText(lit); if (told.textContent !== text) { told.textContent = text; told.style.color = lit.tone; }
  }
  const v = chosenOne(); if (v && !$("card").hidden) $("cardSpeed").lastChild.textContent = nowText(v);
}
$("timesBy").onchange = drawTimes;
$("lights").onchange = e => { V.lights = e.target.checked; request(); };

// Pasos del visor: proyecto y ubicación, calles y puntos en común, y resultados.
let catalog = [], ref = "", flight = null, run = "", pin = null, map = null, overlay = null, turn = 0;
const say = (text, bad) => { if (bad) showSide(true); $("message").textContent = text || ""; $("message").className = bad ? "bad" : ""; };
const node = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
const projectOf = r => catalog.flatMap(c => c.projects).find(p => p.ref === r);
const guard = task => async (...args) => { try { say(""); await task(...args); } catch (e) { say(e instanceof TypeError ? "Se perdió la conexión: revisa que el comando siga abierto en la terminal." : e.message, true); } };

function showSide(on) {
  const aside = document.querySelector("aside"); if (aside.hidden !== on) return;
  aside.hidden = !on; $("showSide").hidden = on;
  if (V.step > 1) { resize(); fitView(); } map?.invalidateSize();
}
$("hideSide").onclick = () => { showSide(false); $("showSide").focus(); };
$("showSide").onclick = () => { showSide(true); $("hideSide").focus(); };

function go(step) {
  if (V.exporting) return say("Espera a que termine el video o cancélalo.", true);
  if (step > 1 && !V.scene) return say("Primero abre un análisis del proyecto.", true);
  say(""); V.step = step; V.playing = false; V.pending = null;
  document.querySelectorAll("[data-step]").forEach(b => b.className = +b.dataset.step === step ? "on" : "");
  [1, 2, 3, 4].forEach(n => $("pane" + n).hidden = n !== step);
  $("map").hidden = step >= 3; $("board").hidden = step === 1; $("bar").hidden = step < 3;
  if (step === 3) V.cell = null;
  drawCard(); $("stage").className = ""; if (step === 2) setMode(defaultMode()); $("hint").hidden = step !== 2;
  if (step > 1) { resize(); fitView(); }
  map?.invalidateSize();
  if (step === 1) showPin(); if (step === 2) showPlace(); if (step >= 3) showResults();
}

// 1. Proyecto
function startMap() {
  if (!window.L) return say("Sin internet no se puede mostrar el mapa; los resultados sí se pueden ver.", true);
  map = L.map("map").setView([20.67, -103.35], 12);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxNativeZoom: 19, maxZoom: 22,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(map);
  overlay = L.layerGroup().addTo(map);
  map.on("click", e => V.step === 1 ? setPin(e.latlng.lat, e.latlng.lng) : mapClick(e.latlng));
}
function setPin(lat, lon) { pin = lat == null ? null : {lat: +(+lat).toFixed(7), lon: +(+lon).toFixed(7)}; showPin(); }
function showPin() {
  overlay?.clearLayers();
  $("where").textContent = pin ? `Ubicado en ${pin.lat}, ${pin.lon}. Si no es ahí, haz clic en el lugar correcto.` : "Sin ubicar: busca el lugar o haz clic en el mapa.";
  if (!pin || !map) return;
  L.circleMarker([pin.lat, pin.lon], {radius: 10, color: "#111", weight: 2, fillColor: "#ffd75e", fillOpacity: 1}).addTo(overlay);
}
function showProject() {
  const p = projectOf(ref);
  $("clientBox").hidden = !!p; $("name").value = p?.name || ""; $("type").value = p?.site_type || "roundabout"; $("address").value = p?.location.address || "";
  $("results").replaceChildren(); setPin(p?.location.lat ?? null, p?.location.lon);
  if (pin) map?.setView([pin.lat, pin.lon], 17);
  $("flights").replaceChildren(...(!p ? [] : [node("h2", {textContent: "Vuelos y análisis"}), ...p.flights.flatMap(f => f.analyses.length
    ? f.analyses.map(a => node("button", {className: "item", onclick: guard(() => openRun(f, a))}, `Abrir ${a.label}`, node("small", {textContent: `Vuelo ${f.id} · ${a.when}`})))
    : [node("p", {className: "dim", textContent: `Vuelo ${f.id}: ${!f.cache ? "falta el barrido (make sweep)" : !f.marked ? "falta marcar sus calles (make mark)" : "falta el análisis (make analyze)"}.`})]),
    ...(p.flights.length ? [] : [node("p", {className: "dim", textContent: "Este proyecto aún no tiene vuelos."})])]));
}
async function loadCatalog(select) {
  catalog = await sendJson("/api/catalog");
  $("project").replaceChildren(...catalog.map(c => { const g = node("optgroup", {label: c.name}); g.append(...c.projects.map(p => new Option(p.name, p.ref))); return g; }), new Option("+ Nuevo proyecto", ""));
  $("client").replaceChildren(...catalog.map(c => new Option(c.name, c.id)), new Option("+ Otro cliente", ""));
  const all = catalog.flatMap(c => c.projects);
  ref = select ?? (all.find(p => p.flights.some(f => f.analyses.length)) || all[0])?.ref ?? "";
  $("project").value = ref; $("client").onchange(); showProject();
}
$("project").onchange = e => { ref = e.target.value; V.scene = null; showProject(); };
$("client").onchange = () => $("newClient").hidden = !!$("client").value;
$("search").onclick = guard(async () => {
  const text = $("address").value.trim(), pair = text.match(/^(-?\d+\.\d+)[,\s]+(-?\d+\.\d+)$/);
  if (!text) return;
  if (pair) { setPin(pair[1], pair[2]); return map?.setView([pin.lat, pin.lon], 17); }
  const found = await (await fetch("https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&accept-language=es&q=" + encodeURIComponent(text))).json();
  if (!found.length) return say("No encontré ese lugar. Prueba con la calle y la ciudad, o pega la coordenada.", true);
  $("results").replaceChildren(...found.map(f => node("button", {type: "button", className: "item", textContent: f.display_name, onclick: () => { $("address").value = f.display_name; $("results").replaceChildren(); setPin(f.lat, f.lon); map?.setView([pin.lat, pin.lon], 17); }})));
});
$("address").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); $("search").click(); } };
$("form").onsubmit = e => { e.preventDefault(); guard(async () => {
  const saved = await sendJson("/api/project", {ref: ref || null, client: $("client").value || null, client_name: $("clientName").value, name: $("name").value, site_type: $("type").value, location: {address: $("address").value, ...(pin || {})}});
  await loadCatalog(saved.ref); say("Proyecto guardado.");
  if (pin) { say("Proyecto guardado. Descargando sus calles de OpenStreetMap..."); const {ways} = await sendJson("/api/map", {ref}); say(`Proyecto guardado con ${ways} calles y edificios del mapa.`); if (V.scene) usePlace(await placeOf()); }
})(); };

const query = () => `?ref=${encodeURIComponent(flight.ref)}&run=${encodeURIComponent(run)}`;
const placeOf = () => sendJson("/api/place" + query());
async function openRun(f, a) {
  flight = f; run = a.id; const mine = ++turn;
  const show = at => { if (mine === turn) prepSteps(at); };
  show({}); $("prep").hidden = false;
  try { await loadRun(f, mine, show); } finally { if (mine === turn) $("prep").hidden = true; }
}
const PREP = [["video", "Leer el video"], ["foto", "Quitar los autos de la foto"], ["recorridos", "Ordenar los recorridos"], ["abrir", "Abrir la vista"]];
function prepSteps({step, percent}) {
  const now = PREP.findIndex(([key]) => key === step);
  $("prepSteps").replaceChildren(...PREP.map(([, text], i) => {
    const li = node("li", {className: i < now ? "done" : i === now ? "now" : "", textContent: text + (i === now && percent != null ? `: ${percent} %` : "")});
    if (i === now && percent != null) li.append(node("progress", {max: 100, value: percent})); return li;
  }));
}
async function loadRun(f, mine, show) {
  const watch = setInterval(async () => { try { const at = await sendJson("/api/progress"); if (at.step) show(at); } catch { /* el envío principal avisa */ } }, 700);
  try { await sendJson("/api/prepare", {ref: f.ref, run}); } finally { clearInterval(watch); }
  show({step: "abrir"});
  const scene = await sendJson("/api/scene" + query()), {tags, kinds: tagKinds} = await sendJson("/api/tags" + query()), photo = new Image();
  photo.src = "/api/photo" + query(); await photo.decode();
  if (mine !== turn) return;
  readTrips(scene); clearTraced();
  Object.assign(V, {scene, photo, tags, tagKinds, frame: 1, cell: null, touched: false}); const place = await placeOf(), ready = !!place.georef; usePlace(place);
  say(""); go(ready ? 3 : V.place.location.lat == null ? 3 : 2);
}

// 2. Calles y puntos en común
function placeHint() {
  const n = V.place.points.length, ask = !!V.pending;
  if (V.mode === "zones") {
    $("hint").textContent = "Haz clic en cada esquina de la zona y presiona Enter para cerrarla. Escape: cancelar."; $("hint").className = "ask"; $("board").className = "pick"; return;
  }
  if (V.mode === "hand" && V.place.location.lat != null) {
    $("hint").textContent = !V.paths ? "Este proyecto no tiene su mapa descargado: guárdalo otra vez en el paso 1." : "Gira el mapa y arrástralo hasta que sus calles queden sobre las de la foto. Rueda: acercar. Mayúsculas y arrastrar: mover la foto.";
    $("hint").className = $("board").className = ""; return;
  }
  $("hint").textContent = V.place.location.lat == null ? "Primero ubica el proyecto en el paso 1." : ask ? `Ahora haz clic en ese mismo punto en el mapa.`
    : n < 4 ? `Haz clic en la foto sobre algo que también se vea en el mapa, como la punta de un camellón. Llevas ${n} de 4.` : "Puedes agregar más puntos para mejorar el ajuste, repartidos alrededor.";
  $("hint").className = ask ? "ask" : ""; $("board").className = ask ? "" : "pick"; $("map").className = $("map").className.replace(" pick", "") + (ask ? " pick" : "");
}
function showPlace() {
  $("title2").textContent = projectOf(ref).name;
  const {points, georef, location, problem, on_map: onMap, ways} = V.place;
  $("points").replaceChildren(...points.map((p, i) => { const e = georef?.errors[i], b = node("b", {textContent: i + 1}); b.style.background = "#ffd75e";
    return node("div", {className: "row"}, b, node("span", {textContent: e == null ? "Marcado" : `Error ${e} m`, style: e > 5 ? "color:var(--bad)" : ""}), node("button", {textContent: "Quitar", onclick: guard(() => keep(points.filter(q => q !== p)))})); }));
  const errors = georef?.errors.filter(e => e != null) || [];
  $("fit").textContent = problem || (!georef ? "Con 3 puntos se relaciona; con 4 o más también se mide el error." : errors.length ? `Error típico ${middle(errors)} m. Un píxel mide ${georef.meters_per_pixel.toFixed(2)} m.` : "Relacionado. Agrega otro punto para medir el error.");
  $("known").replaceChildren(...[...new Set(ways.map(w => w.tags.name).filter(Boolean))].sort().map(n => node("option", {value: n})));
  $("streets").replaceChildren(...streetNumbers().map(n => { const b = node("b", {textContent: n}); b.style.background = color(n);
    const field = node("input", {value: V.place.streets[n] || "", placeholder: V.scene.streets[n], ariaLabel: `Nombre de la calle ${n}`}); field.setAttribute("list", "known"); field.dataset.street = n;
    const row = node("div", {className: "row"}, b, field), enter = onMap["O" + n], leave = onMap["D" + n], s = enter || leave;
    if (s && !sameName(s, field.value) && !sameName(leave, field.value)) row.append(node("button", {className: "hintName", textContent: "Usar " + s, title: "Nombre en OpenStreetMap", onclick: guard(async () => { field.value = s; await keep(V.place.points); })}));
    field.onchange = guard(() => keep(V.place.points));
    const note = !location.lat || (!points.length && !V.place.align) ? "Empata el mapa para comprobar el nombre." : !s ? "Sin una calle con nombre cerca en el mapa." : enter && leave && !sameName(enter, leave) ? `En el mapa se entra por ${enter} y se sale por ${leave}.` : sameName(s, field.value) ? "✓ Coincide con el mapa." : `En el mapa: ${s}.`;
    return node("div", {}, row, node("p", {className: "dim onMap", textContent: V.paths ? note : ""})); }));
  $("zones").replaceChildren(...V.place.zones.map((z, i) => node("div", {className: "row"}, node("span", {textContent: `Zona ${i + 1}`}), node("button", {textContent: "Quitar", onclick: guard(async () => { V.place.zones = V.place.zones.filter(q => q !== z); await keep(points); })}))));
  overlay?.clearLayers();
  if (map) {
    points.forEach((p, i) => L.marker([p.lat, p.lon], {icon: L.divIcon({className: "", html: `<div style="width:22px;height:22px;border-radius:11px;background:#ffd75e;border:2px solid #111;text-align:center;font:700 12px/18px system-ui;color:#111">${i + 1}</div>`, iconSize: [22, 22]})}).addTo(overlay));
    if (georef) for (const m of V.scene.marks) L.polyline(m.line.map(p => toPlace(...p)), {color: color(m.street), weight: 6}).bindTooltip(m.kind + m.street).addTo(overlay);
    if (location.lat != null && !points.length) map.setView([location.lat, location.lon], 18);
  }
  const a = V.align; $("turn").value = a.turn; $("turnText").textContent = `${a.turn}°`; $("size").value = -Math.log(a.scale / firstScale()) / Math.LN2 * 100;
  placeHint(); request();
}
const plain = text => (text || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase(), sameName = (a, b) => plain(a) === plain(b);
const names = () => Object.fromEntries([...document.querySelectorAll("[data-street]")].map(i => [i.dataset.street, i.value]));
async function keep(points) { const place = await sendJson("/api/place", {ref: flight.ref, run, points, zones: V.place.zones, streets: names(), align: V.touched ? V.align : V.place.align}); V.pending = null; usePlace(place); showPlace(); }
const mapClick = guard(async p => { if (V.step !== 2 || !V.pending) return; await keep([...V.place.points, {...V.pending, lat: p.lat, lon: p.lng}]); });
$("over").oninput = e => { V.over = e.target.value / 100; request(); };

// Empate a mano: el mapa gira y crece alrededor de la ubicación del proyecto
const middle = list => [...list].sort((a, b) => a - b)[list.length >> 1];
const firstScale = () => 4.6 / (middle(V.scene.vehicles.filter(v => v.group === "ligeros").map(v => v.length)) || 18);
function usePlace(place) {
  if (!V.touched) {
    const [x, y] = marksCenter();
    V.align = place.align || {x, y, turn: 0, scale: firstScale()};
  }
  if (place.location.lat != null && place.points.length < 3) place.georef = {matrix: alignMatrix(V.align), errors: [], meters_per_pixel: V.align.scale};
  setPlace(place);
}
const defaultMode = () => V.place.points.length ? "points" : "hand";
function setMode(mode) {
  const single = mode !== "points";
  V.mode = mode; V.pending = null; V.draft = mode === "zones" ? [] : null; $("newZone").classList.toggle("on", mode === "zones");
  document.querySelectorAll("[data-mode]").forEach(b => b.classList.toggle("on", b.dataset.mode === mode));
  $("hand").hidden = mode !== "hand"; $("byPoints").hidden = single; $("map").hidden = single; $("stage").className = single ? "" : "split";
}
const reframe = () => { resize(); fitView(); map?.invalidateSize(); showPlace(); };
$("newZone").onclick = () => { setMode(V.mode === "zones" ? defaultMode() : "zones"); reframe(); };
const closeZone = guard(async () => {
  if (V.draft.length < 3) return say("Marca al menos tres esquinas.", true);
  V.place.zones = [...V.place.zones, V.draft]; setMode(defaultMode()); await keep(V.place.points); reframe();
});
document.querySelectorAll("[data-mode]").forEach(b => b.onclick = guard(async () => {
  if (b.dataset.mode === "hand" && V.place.points.length >= 3) {
    const m = V.place.georef.matrix, home = toPixel(V.place.location.lat, V.place.location.lon);
    V.align = {x: home[0], y: home[1], turn: +(Math.atan2(m[1][0], m[0][0]) / RAD).toFixed(1), scale: V.place.georef.meters_per_pixel}; V.touched = true;
    say("Para ajustar a mano quité los puntos; el mapa quedó donde estaba."); await keep([]);
  }
  setMode(b.dataset.mode); reframe();
}));
let moving = 0;
function adjust(change) { V.align = {...V.align, ...change}; V.touched = true; $("turnText").textContent = `${V.align.turn}°`; moving ||= requestAnimationFrame(() => { moving = 0; usePlace(V.place); }); }
$("turn").oninput = e => adjust({turn: +e.target.value});
$("size").oninput = e => adjust({scale: firstScale() * 2 ** (-e.target.value / 100)});
$("autoAlign").onclick = guard(async () => {
  $("autoAlign").disabled = true; say("Empatando con los recorridos...");
  try {
    const {align, inside} = await sendJson("/api/align", {ref: flight.ref, run, align: V.align});
    adjust(align); await keep([]);
    const share = `${Math.round(100 * inside)} % de los recorridos cae dentro de una calle del mapa.`;
    if (inside < .6) say(share + " Todavía no empata: acomódalo más cerca a mano y repite.", true); else say("Listo: " + share);
  } finally { $("autoAlign").disabled = false; }
});
window.saveMap = guard(() => keep(V.place.points));
$("turn").onchange = $("size").onchange = window.saveMap;
window.grabMap = e => V.step === 2 && V.mode === "hand" && V.paths && !e.shiftKey ? {...V.align} : null;
window.moveMap = (from, dx, dy) => adjust({x: from.x + dx, y: from.y + dy});
$("savePlace").onclick = guard(async () => { await keep(V.place.points); go(3); });

// 3. Resultados
const inGroup = v => V.kinds[v.group] !== false;
const counted = v => v.trip && inGroup(v) && entered(v.trip);
const fateName = t => t.destination ? ` a ${streetName(t.fate)}` : t.fate === "lost" ? ", requiere revisión manual" : ", sin salir";
function showResults() {
  $("title3").textContent = $("title4").textContent = projectOf(ref).name; $("seek").max = V.scene.frames; $("credit").hidden = !V.paths || (V.back !== "map" && !V.solid);
  V.shown = V.scene.vehicles.filter(v => inGroup(v) && (tagOf(v) || (!V.special && (v.trip || ((v.parked ? V.parked : V.others) && !inZone(v))))));
  $("back").options[1].disabled = !V.paths; $("back").options[1].textContent = V.paths ? "Mapa de calles" : "Mapa de calles (falta relacionarlo en el paso 2)";
  document.querySelectorAll("[data-live]").forEach(b => b.classList.toggle("on", !!b.dataset.live === V.live));
  tallied = ""; tally(); tick(); drawTimes(); drawTagged(); loadTimes().catch(e => say(e.message, true));
}
// Entradas de cada calle hasta el momento, contra las de todo el análisis; cada tipo es otro tono de su color
const KINDS = [["ligeros", "Ligeros", "ligero"], ["pesados", "Pesados", "pesado"], ["dos_ruedas", "Dos ruedas", "de dos ruedas"]];
const shade = (tone, kind) => kind === "pesados" ? `color-mix(in oklab, ${tone} 64%, #000)` : kind === "dos_ruedas" ? `color-mix(in oklab, ${tone} 38%, #fff)` : tone;
function drawProgress(all, streets) {
  const whole = V.scene.vehicles.filter(v => v.trip && inGroup(v)), from = (list, n) => list.filter(v => v.trip.from === n).length;
  const most = Math.max(1, ...streets.map(n => from(whole, n)));
  const key = node("div", {className: "kindKey"}, ...KINDS.map(([kind, text]) => { const i = node("i"); i.style.background = shade("#8b98a3", kind); return node("span", {}, i, text); }));
  $("progress").replaceChildren(key, ...streets.map(n => {
    const now = from(all, n), total = from(whole, n), dot = node("b", {textContent: n}), bar = node("div", {className: "bar"}), told = [];
    dot.style.color = color(n);
    for (const [kind, , one] of KINDS) {
      const count = all.filter(v => v.group === kind && v.trip.from === n).length; if (!count) continue;
      const part = node("i"); part.style.cssText = `width:${100 * count / most}%;background:${shade(color(n), kind)}`; bar.append(part);
      told.push(`${count} ${one}${count > 1 && kind !== "dos_ruedas" ? "s" : ""}`);
    }
    return node("div", {className: "flow"}, node("div", {}, dot, node("span", {textContent: streetName(n)}), node("b", {textContent: V.live ? `${now} de ${total}` : total})), bar, node("small", {textContent: told.join(" · ") || "Sin entradas todavía"}));
  }));
}
let tallied = "", talliedAt = 0;
function tally() {
  const at = performance.now(); if (V.step !== 4 || (V.playing && at - talliedAt < 200)) return;
  talliedAt = at;
  const all = V.scene.vehicles.filter(counted), cells = {}, streets = streetNumbers(), tos = [...streets, "lost", "open"];
  for (const v of all) { const k = v.trip.from + ">" + stateNow(v.trip); cells[k] = (cells[k] || 0) + 1; }
  const now = JSON.stringify([cells, V.cell, [...V.traced], V.kinds, V.live]); if (now === tallied) return; tallied = now;
  const sum = (from, to) => Object.entries(cells).reduce((n, [k, c]) => { const [f, t] = k.split(">"); return n + ((!from || f === from) && (!to || t === to) ? c : 0); }, 0);
  const cell = (from, to) => { const n = sum(from, to), on = V.cell && V.cell.from === from && V.cell.to === to;
    return n ? node("td", {}, node("button", {className: on ? "on" : "", textContent: n, onclick: () => { V.cell = on ? null : {from, to}; tally(); request(); }})) : node("td", {className: "none", textContent: "0"}); };
  const head = n => { const i = node("i"); i.style.background = color(n); return i; };
  $("matrix").replaceChildren(node("table", {},
    node("tr", {}, node("th", {textContent: "O \\ D"}), ...streets.map(n => node("th", {title: streetName(n)}, head(n), "D" + n)), node("th", {textContent: "Revisar", title: "Requiere revisión manual: el sistema dejó de verlo antes de que saliera"}), node("th", {textContent: "Sigue", title: "Sin salir todavía"}), node("th", {textContent: "Total"})),
    ...streets.map(n => node("tr", {}, node("th", {title: streetName(n)}, head(n), "O" + n), ...tos.map(t => cell(n, t)), cell(n, null))),
    node("tr", {}, node("th", {textContent: "Total"}), ...tos.map(t => cell(null, t)), node("th", {textContent: all.length}))));
  const lost = sum(null, "lost"), open = sum(null, "open");
  $("summary").textContent = `${all.length} vehículos entraron${V.live ? " hasta ahora" : ""}: ${all.length - lost - open} salieron, ${lost} requieren revisión manual y ${open} ${V.live ? "siguen" : "seguían"} ahí.`;
  drawProgress(all, streets);
  $("chosen").replaceChildren();
  if (V.cell) $("chosen").append(node("h2", {textContent: "Vehículos de esa casilla"}), ...all.filter(v => inCell(v, V.cell)).map(v => { const t = v.trip;
    const b = node("button", {className: "item", onclick: () => { trace(v); if (V.traced.has(v.id)) { V.frame = Math.max(1, t.in); window.onTick(); } }}, `Vehículo ${t.number}: ${streetName(t.from)}${fateName(t)}`, node("small", {textContent: `Entró a los ${frameClock(t.in, V.scene.fps)}${t.out ? " y tardó " + Math.round((t.out - t.in) / V.scene.fps) + " s" : ""}`}));
    if (V.traced.has(v.id)) b.style.borderColor = "var(--act)"; return b; }));
}
// Vehículos con su recorrido dibujado; el último es el que se puede seguir
function trace(v) {
  if (V.traced.delete(v.id)) V.chosen = [...V.traced].pop() ?? null; else { V.traced.add(v.id); V.chosen = v.id; }
  const t = v.trip; $("untrace").hidden = !V.traced.size;
  say(!V.traced.has(v.id) ? "" : !t ? "Vehículo sin entrada registrada: se dibuja todo lo que se vio." : `Vehículo ${t.number}: de ${streetName(t.from)}${fateName(t)}.`);
  tally(); drawCard(); request();
}
function clearTraced() { V.traced.clear(); V.chosen = null; $("untrace").hidden = true; drawCard(); }
$("untrace").onclick = () => { clearTraced(); setFollow(false); say(""); tally(); request(); };
window.onVehicleClick = trace;
function tick() {
  $("seek").value = Math.round(V.frame); $("time").textContent = `${frameClock(Math.round(V.frame), V.scene.fps)} de ${frameClock(V.scene.frames, V.scene.fps)}`;
  $("play").textContent = V.playing ? "Pausa" : "Correr"; if (V.live) tally(); moveTimes();
}
window.onTick = tick;
window.onBoardClick = (x, y) => {
  if (V.step === 2) { if (V.mode === "zones") { V.draft.push([x, y]); return request(); } if (V.mode === "hand") return; if (V.place.location.lat == null) return; V.pending = {x, y}; placeHint(); return request(); }
  const near = V.shown.map(v => [spot(v, V.frame), v]).filter(([p]) => p).map(([p, v]) => [Math.hypot(p[0] - x, p[1] - y), v]).sort((a, b) => a[0] - b[0])[0];
  if (near && near[0] < 12) trace(near[1]);
};
const toggle = () => { if (V.frame >= V.scene.frames) V.frame = 1; V.playing = !V.playing; tick(); request(); };
let solidView = null;
async function openSolid() {
  try { return solidView ||= await import("/viewer_3d.js"); } catch (e) { console.warn(e); throw new Error("No se pudo abrir la vista 3D: necesita internet y aceleración gráfica en el navegador."); }
}
document.querySelectorAll("[data-view]").forEach(b => b.onclick = guard(async () => {
  const deep = b.dataset.view === "3";
  if (deep && !V.seen3d) {
    say("Abriendo la vista 3D..."); await openSolid(); V.seen3d = true;
    V.paint = $("paint").value = "color"; say("Arrastra para girar, rueda para acercar y botón derecho para mover. Clic en un vehículo: dibujar su recorrido.");
  }
  V.solid = deep ? solidView : null; setFollow(false);
  document.querySelectorAll("[data-view]").forEach(q => q.classList.toggle("on", q === b));
  canvas.hidden = deep; $("solid").hidden = !deep; $("fitView").hidden = deep; $("cameras").hidden = !deep; $("buildBox").hidden = !deep || !V.paths;
  showResults(); request();
}));
document.querySelectorAll("[data-look]").forEach(b => b.onclick = () => { setFollow(false); V.solid.look(b.dataset.look); });
function setFollow(on) { V.follow = on; $("follow").classList.toggle("on", on); request(); }
$("follow").onclick = () => {
  if (!V.chosen) return say("Primero haz clic en un vehículo y luego presiona Seguir.", true);
  setFollow(!V.follow);
};
$("buildings").onchange = e => { V.buildings = e.target.checked; request(); };
$("play").onclick = toggle; $("fitView").onclick = fitView;
$("seek").oninput = e => { V.playing = false; V.frame = +e.target.value; tick(); request(); };
$("speed").onchange = e => V.speed = +e.target.value;
$("paint").onchange = e => { V.paint = e.target.value; request(); };
document.querySelectorAll("[data-kind]").forEach(c => c.onchange = () => { V.kinds[c.dataset.kind] = c.checked; V.cell = null; showResults(); request(); });
$("arrows").onchange = e => { V.arrows = e.target.checked; request(); };
$("back").onchange = e => { V.back = e.target.value; showResults(); request(); };
document.querySelectorAll("[data-live]").forEach(b => b.onclick = () => { V.live = !!b.dataset.live; showResults(); });
$("parked").onchange = e => { V.parked = e.target.checked; showResults(); request(); };
$("others").onchange = e => { V.others = e.target.checked; showResults(); request(); };
document.querySelectorAll("[data-step]").forEach(b => b.onclick = () => go(+b.dataset.step));
document.addEventListener("click", e => { if (e.target.closest("button")) e.target.closest("button").blur(); });
document.addEventListener("keydown", e => {
  if (e.key === "Enter" && V.step === 2 && V.mode === "zones" && !e.target.matches("input,button")) return closeZone();
  if (e.key === "Escape" && V.step === 2) { if (V.mode === "zones") return $("newZone").onclick(); V.pending = null; placeHint(); request(); }
  if (e.code === "Space" && V.step >= 3 && !e.target.matches("input:not([type=range]):not([type=checkbox]),select")) { e.preventDefault(); toggle(); }
});
// El reporte regresa aquí con el análisis y el paso en la dirección
startMap(); go(1); guard(async () => {
  const from = new URLSearchParams(location.search), at = from.get("ref"), id = from.get("run");
  history.replaceState(null, "", "/");
  await loadCatalog(at ? at.split("/").slice(0, 2).join("/") : undefined);
  const f = projectOf(ref)?.flights.find(f => f.ref === at), a = f?.analyses.find(a => a.id === id);
  if (a) { await openRun(f, a); if (V.scene) go(+from.get("step") || 3); }
})();

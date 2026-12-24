// Lienzo del visor: foto o mapa, líneas O/D y vehículos. Dibuja solo cuando algo cambia.
const $ = id => document.getElementById(id);
// Okabe-Ito: se distinguen también con daltonismo
const PALETTE = ["#e69f00", "#56b4e9", "#009e73", "#f0e442", "#d55e00", "#cc79a7", "#0072b2", "#ffffff"];
const GROUPS = {ligeros: "#56b4e9", pesados: "#e69f00", dos_ruedas: "#ff4df0"};
const NEON = "#b6ff00", GRAY = "#b9c2ca", EARTH = 6371008.8, RAD = Math.PI / 180;
const V = {scene: null, place: null, photo: null, frame: 1, playing: false, speed: 1, z: 1, ox: 0, oy: 0,
  paint: "origin", kinds: {ligeros: true, pesados: true, dos_ruedas: true}, arrows: true, back: "photo", live: true, others: true, parked: false, draft: null, exporting: false, solid: null, follow: false, buildings: true, over: .55, cell: null, times: null, lights: true, chosen: null, traced: new Set(), step: 1, pending: null, paths: null, mode: "hand", tilt: 0};
const canvas = $("canvas");
let ctx = canvas.getContext("2d"), dirty = false, last = 0;

const color = number => PALETTE[(number - 1) % PALETTE.length];
const streetName = number => V.place?.streets[number] || V.scene.streets[number] || "Calle " + number;
const streetNumbers = () => Object.keys(V.scene.streets).sort((a, b) => a - b);
// Se resuelve una vez al abrir: de qué calle viene cada vehículo (from) y a cuál sale, o "lost" u "open" (fate)
function readTrips({streets, vehicles}) {
  const number = name => Object.keys(streets).find(n => (streets[n].trim() || "Calle " + n) === name);
  for (const v of vehicles) { const t = v.trip = v.trips[0]; if (t) { t.from = number(t.origin); t.fate = t.destination ? number(t.destination) : t.reason === "track_lost" ? "lost" : "open"; } }
}
function marksCenter() {
  const pts = V.scene.marks.flatMap(m => m.line);
  return [0, 1].map(i => pts.length ? pts.reduce((n, p) => n + p[i], 0) / pts.length : V.scene.size[i] / 2);
}

function request() { if (!dirty) { dirty = true; requestAnimationFrame(paintAll); } }
function resize() {
  const r = $("board").getBoundingClientRect(), d = devicePixelRatio || 1;
  if (!r.width) return;
  canvas.width = Math.round(r.width * d); canvas.height = Math.round(r.height * d); request();
}
// La foto se dibuja girada V.tilt radianes para que el norte quede arriba, igual que el mapa
const swing = (x, y, a = V.tilt) => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
const mapTurn = () => { const m = V.place?.georef?.matrix; return m ? Math.atan2(m[1][0], m[0][0]) : 0; };
function alignMatrix({x, y, turn, scale}) {
  const c = Math.cos(turn * RAD) * scale, s = Math.sin(turn * RAD) * scale;
  return [[c, s, -c * x - s * y], [s, -c, -s * x + c * y], [0, 0, 1]];
}
function fitView() {
  const r = $("board").getBoundingClientRect(); if (!V.scene || !r.width) return;
  V.tilt = V.step === 2 && V.mode === "points" ? -mapTurn() : 0;
  const all = V.scene.marks.flatMap(m => m.line), pts = all.map(p => swing(...p)), xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), m = 70;
  const [x0, x1, y0, y1] = pts.length ? [Math.min(...xs) - m, Math.max(...xs) + m, Math.min(...ys) - m, Math.max(...ys) + m] : [0, V.scene.size[0], 0, V.scene.size[1]];
  V.z = Math.min(r.width / (x1 - x0), r.height / (y1 - y0));
  V.ox = r.width / 2 - V.z * (x0 + x1) / 2; V.oy = r.height / 2 - V.z * (y0 + y1) / 2; request();
}

// Metros ↔ píxeles del video
function inverse(m) {
  const [[a, b, c], [d, e, f], [g, h, i]] = m, k = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
  return [[e * i - f * h, c * h - b * i, b * f - c * e], [f * g - d * i, a * i - c * g, c * d - a * f], [d * h - e * g, b * g - a * h, a * e - b * d]].map(r => r.map(v => v / k));
}
const project = (m, x, y) => { const w = m[2][0] * x + m[2][1] * y + m[2][2]; return [(m[0][0] * x + m[0][1] * y + m[0][2]) / w, (m[1][0] * x + m[1][1] * y + m[1][2]) / w]; };
function toPixel(lat, lon) {
  const o = V.place.location;
  return project(V.place.inverse, (lon - o.lon) * RAD * EARTH * Math.cos(o.lat * RAD), (lat - o.lat) * RAD * EARTH);
}
function toPlace(x, y) {
  const o = V.place.location, [e, n] = project(V.place.georef.matrix, x, y);
  return [o.lat + n / EARTH / RAD, o.lon + e / EARTH / RAD / Math.cos(o.lat * RAD)];
}
const WIDTHS = {motorway: 14, trunk: 14, primary: 13, secondary: 11, tertiary: 9, residential: 7, unclassified: 7, service: 4, footway: 1.5, path: 1.5, cycleway: 2, steps: 1.5};
function setPlace(place) {
  V.place = place; V.paths = null;
  if (place?.georef && place.ways.length) {
    place.inverse = inverse(place.georef.matrix);
    V.paths = {parks: new Path2D(), buildings: new Path2D(), roads: [], labels: []};
    const seen = {};
    for (const {tags, line} of place.ways) {
      const pts = line.map(p => toPixel(...p)), path = new Path2D();
      pts.forEach((p, i) => i ? path.lineTo(...p) : path.moveTo(...p));
      if (tags.building) V.paths.buildings.addPath(path);
      else if (!tags.highway) V.paths.parks.addPath(path);
      else if (tags.tunnel && tags.tunnel !== "no") continue;
      else {
        const kind = tags.highway.replace("_link", ""), meters = tags.lanes ? tags.lanes * 3.3 : WIDTHS[kind] || 5;
        V.paths.roads.push({path, width: meters / place.georef.meters_per_pixel, foot: meters < 3});
        if (tags.name) pts.slice(1).forEach((q, i) => {
          const p = pts[i], long = Math.hypot(q[0] - p[0], q[1] - p[1]), mid = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
          const inside = mid[0] > 0 && mid[1] > 0 && mid[0] < V.scene.size[0] && mid[1] < V.scene.size[1];
          if (inside && long > (seen[tags.name]?.long || 0)) seen[tags.name] = {long, mid, name: tags.name, turn: Math.atan2(q[1] - p[1], q[0] - p[0])};
        });
      }
    }
    V.paths.labels = Object.values(seen);
  }
  request();
}
function drawMap(alpha) {
  if (!V.paths) return;
  ctx.save(); ctx.globalAlpha = alpha; ctx.lineCap = ctx.lineJoin = "round";
  if (alpha === 1) { ctx.fillStyle = "#e9ebe6"; const [w, h] = V.scene.size; ctx.fillRect(-w, -h, 3 * w, 3 * h); }
  ctx.fillStyle = "#c5dbb6"; ctx.fill(V.paths.parks);
  ctx.fillStyle = "#cfcac3"; ctx.strokeStyle = "#a9a39a"; ctx.lineWidth = 1; ctx.fill(V.paths.buildings); ctx.stroke(V.paths.buildings);
  for (const casing of [true, false]) for (const road of V.paths.roads) {
    if (road.foot && casing) continue;
    ctx.strokeStyle = casing ? "#9aa2a8" : road.foot ? "#d3d6d0" : "#ffffff"; ctx.lineWidth = road.foot ? 2 : road.width + (casing ? 2 : 0); ctx.stroke(road.path);
  }
  drawNames(); ctx.restore();
}
function drawNames() {
  ctx.fillStyle = "#333b42"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.font = `600 ${13 / V.z}px system-ui`;
  for (const t of V.paths.labels) {
    ctx.save(); ctx.translate(...t.mid); ctx.rotate(Math.abs(t.turn) > Math.PI / 2 ? t.turn + Math.PI : t.turn);
    ctx.lineWidth = 3 / V.z; ctx.strokeStyle = "#ffffff"; ctx.strokeText(t.name, 0, 0); ctx.fillText(t.name, 0, 0); ctx.restore();
  }
}

// Para empatar: ejes delgados y contornos, que dejan ver los carriles de la foto debajo
function drawGuide(alpha) {
  if (!V.paths) return;
  const u = 1 / V.z; ctx.save(); ctx.globalAlpha = alpha; ctx.lineCap = ctx.lineJoin = "round";
  ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.2 * u; ctx.stroke(V.paths.buildings);
  for (const [tone, wide] of [["#101418", 6], ["#39d5ff", 3]]) for (const road of V.paths.roads) if (!road.foot) { ctx.strokeStyle = tone; ctx.lineWidth = wide * u; ctx.stroke(road.path); }
  ctx.globalAlpha = Math.min(1, 1.6 * alpha); drawNames(); ctx.restore();
}

function drawLines(labels) {
  const u = 1 / V.z;
  ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.font = `700 ${12 * u}px system-ui`;
  for (const m of V.scene.marks) {
    const [a, b] = m.line, mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], long = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const d = [-(b[1] - a[1]) / long * m.side, (b[0] - a[0]) / long * m.side], out = m.kind === "O" ? -1 : 1, away = 26 * u;
    if (!labels) { ctx.strokeStyle = "#111"; ctx.lineWidth = 5 * u; line(a, b); ctx.strokeStyle = color(m.street); ctx.lineWidth = 3 * u; line(a, b); continue; }
    const at = [mid[0] + d[0] * out * away, mid[1] + d[1] * out * away];
    ctx.beginPath(); ctx.arc(...at, 13 * u, 0, 7); ctx.fillStyle = color(m.street); ctx.fill(); ctx.lineWidth = 1.5 * u; ctx.strokeStyle = "#111"; ctx.stroke();
    ctx.fillStyle = "#111"; upright(m.kind + m.street, ...at);
    const lit = lightOf(m); if (!lit) continue;
    const [x, y] = [at[0] + 22 * u, at[1] - 14 * u], half = lit.left === null ? 0 : 5 * u;
    ctx.beginPath(); ctx.roundRect(x - 9 * u - half, y - 9 * u, 18 * u + 2 * half, 18 * u, 9 * u); ctx.fillStyle = lit.tone; ctx.fill(); ctx.lineWidth = 2 * u; ctx.stroke();
    if (half) { ctx.fillStyle = "#111"; upright(lit.left, x, y); }
  }
}
function upright(text, x, y) { ctx.save(); ctx.translate(x, y); ctx.rotate(-V.tilt); ctx.fillText(text, 0, 0); ctx.restore(); }
function line(a, b) { ctx.beginPath(); ctx.moveTo(...a); ctx.lineTo(...b); ctx.stroke(); }

function spot(v, frame) {
  const k = (frame - v.start) / V.scene.step, n = v.path.length / 3;
  if (k < 0 || k > n - 1) return null;
  const i = Math.floor(k) * 3, j = Math.min(i + 3, v.path.length - 3), t = k - Math.floor(k), p = v.path;
  const turn = ((p[j + 2] - p[i + 2] + 540) % 360) - 180;
  return [(p[i] + (p[j] - p[i]) * t) / 10, (p[i + 1] + (p[j + 1] - p[i + 1]) * t) / 10, (p[i + 2] + turn * t) * RAD];
}
// En "Hasta este momento" un vehículo todavía no tiene el final que tendrá
const liveNow = () => V.live && V.step === 4;
const stateNow = t => liveNow() && (t.out || t.end) > V.frame ? "open" : t.fate;
const entered = t => !liveNow() || t.in <= V.frame;
const inCell = ({trip: t}, cell) => t && entered(t) && (!cell.from || t.from === cell.from) && (!cell.to || stateNow(t) === cell.to);
const picked = v => !V.cell || inCell(v, V.cell);
function tint(v, frame) {
  const t = v.trip;
  if (V.paint === "color") return v.group === "dos_ruedas" ? GROUPS.dos_ruedas : v.color;
  if (V.paint === "group") return GROUPS[v.group] || GRAY;
  if (!t || frame < t.in) return GRAY;
  if (V.paint === "destination") return t.destination ? color(t.fate) : GRAY;
  return color(t.from);
}
function shape(v, fill) {
  const l = v.length, w = v.width, r = Math.min(w / 3, 2.5);
  ctx.fillStyle = fill; ctx.strokeStyle = v.group === "dos_ruedas" ? GROUPS.dos_ruedas : "#0009"; ctx.lineWidth = v.group === "dos_ruedas" ? 1.6 : .8;
  ctx.beginPath(); ctx.roundRect(-l / 2, -w / 2, l, w, r); ctx.fill(); ctx.stroke();
  if (v.group === "dos_ruedas") return;
  ctx.fillStyle = "#16202acc";
  ctx.fillRect(l * (v.group === "pesados" ? .36 : .12), -w * .38, l * .1, w * .76);
  if (v.group !== "pesados") ctx.fillRect(-l * .34, -w * .34, l * .08, w * .68);
}
// Calle de entrada si ya entró y se pidió la ficha; si no, nada
const cameFrom = v => V.arrows && v.trip && V.frame >= v.trip.in ? v.trip.from : null;
// El vehículo activo: el último que se eligió y al que sigue la cámara
function halo(v) {
  ctx.beginPath(); ctx.ellipse(0, 0, v.length / 2 + 7, v.width / 2 + 8, 0, 0, 7);
  ctx.fillStyle = NEON + "55"; ctx.fill(); ctx.strokeStyle = "#111"; ctx.lineWidth = 5; ctx.stroke(); ctx.strokeStyle = NEON; ctx.lineWidth = 3; ctx.stroke();
}
function chip(street) {
  ctx.beginPath(); for (let i = 0; i < 6; i++) ctx.lineTo(3.4 * Math.cos(i * Math.PI / 3), 3.4 * Math.sin(i * Math.PI / 3)); ctx.closePath();
  ctx.fillStyle = color(street); ctx.fill(); ctx.strokeStyle = "#111"; ctx.lineWidth = .9; ctx.stroke();
}
// Recorrido de la entrada a la salida; sin entrada registrada, todo lo que se vio. Detenido no suma puntos: se amontonarían
function trailOf(v) {
  if (v.trail) return v.trail;
  const t = v.trip, stop = t ? t.out || t.end : Infinity, points = [], at = [];
  for (let i = 0, f = v.start; i < v.path.length; i += 3, f += V.scene.step) if (f >= (t?.in || 0) && f <= stop) {
    const p = [v.path[i] / 10, v.path[i + 1] / 10], last = points.at(-1);
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 6) { points.push(p); at.push(f); }
  }
  return v.trail = {points, at};
}
const trailColor = v => v.trip ? color(v.trip.from) : "#ffffff";
const travelled = ({at}) => Math.max(0, at.findLastIndex(f => f <= V.frame));
function stroke(points, tone, wide, alpha) {
  ctx.beginPath(); for (const p of points) ctx.lineTo(...p);
  ctx.strokeStyle = tone; ctx.lineWidth = wide / V.z; ctx.globalAlpha = alpha; ctx.stroke();
}
function drawVehicles() {
  ctx.lineCap = ctx.lineJoin = "round";
  for (const v of V.shown) {
    if (V.traced.has(v.id)) {
      const trail = trailOf(v); stroke(trail.points, "#111", 6, .45); stroke(trail.points, trailColor(v), 4, .45);
      stroke(trail.points.slice(0, travelled(trail) + 1), trailColor(v), 4, 1);
    } else if (V.cell && picked(v)) stroke(trailOf(v).points, trailColor(v), 1.6, .55);
  }
  for (const v of V.shown) {
    const t = v.trip, p = spot(v, V.frame), on = picked(v) || V.traced.has(v.id);
    if (p) {
      ctx.save(); ctx.globalAlpha = on ? (t && (V.frame > (t.out || Infinity)) ? .6 : 1) : .18;
      ctx.translate(p[0], p[1]); ctx.rotate(p[2]); if (v.id === V.chosen) halo(v); shape(v, tint(v, V.frame)); if (V.paint !== "origin" && cameFrom(v)) chip(cameFrom(v)); ctx.restore();
      if (tagOf(v)) drawTag(v, p[0], p[1]);
    }
    if (t?.reason === "track_lost" && !t.destination && on && V.frame > t.end && V.frame < t.end + 90) {
      const q = v.path.slice(-3), s = 6 / V.z; ctx.globalAlpha = 1; ctx.strokeStyle = "#ff4d4d"; ctx.lineWidth = 3 / V.z;
      line([q[0] / 10 - s, q[1] / 10 - s], [q[0] / 10 + s, q[1] / 10 + s]); line([q[0] / 10 - s, q[1] / 10 + s], [q[0] / 10 + s, q[1] / 10 - s]);
    }
  }
  ctx.globalAlpha = 1;
}
function drawZones() {
  const u = 1 / V.z;
  for (const zone of [...V.place.zones, ...(V.draft ? [V.draft] : [])]) {
    ctx.beginPath(); zone.forEach((p, i) => i ? ctx.lineTo(...p) : ctx.moveTo(...p));
    if (zone !== V.draft) ctx.closePath();
    ctx.fillStyle = "#ff7b7b44"; ctx.fill(); ctx.strokeStyle = "#ff7b7b"; ctx.lineWidth = 2 * u; ctx.stroke();
    if (zone === V.draft) for (const p of zone) { ctx.beginPath(); ctx.arc(...p, 5 * u, 0, 7); ctx.fillStyle = "#ff7b7b"; ctx.fill(); }
  }
}
function inZone(v) {
  const k = Math.floor(v.path.length / 6) * 3, x = v.path[k] / 10, y = v.path[k + 1] / 10;
  return V.place.zones.some(z => z.reduce((inside, [ax, ay], i) => {
    const [bx, by] = z[(i || z.length) - 1];
    return (ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax ? !inside : inside;
  }, false));
}
function drawPoints() {
  const u = 1 / V.z, all = [...V.place.points, ...(V.pending ? [V.pending] : [])];
  ctx.font = `700 ${12 * u}px system-ui`;
  all.forEach((p, i) => {
    ctx.strokeStyle = "#111"; ctx.lineWidth = 4 * u; line([p.x - 9 * u, p.y], [p.x + 9 * u, p.y]); line([p.x, p.y - 9 * u], [p.x, p.y + 9 * u]);
    ctx.strokeStyle = "#ffd75e"; ctx.lineWidth = 2 * u; line([p.x - 9 * u, p.y], [p.x + 9 * u, p.y]); line([p.x, p.y - 9 * u], [p.x, p.y + 9 * u]);
    ctx.fillStyle = "#ffd75e"; ctx.beginPath(); ctx.arc(p.x + 15 * u, p.y - 13 * u, 9 * u, 0, 7); ctx.fill(); ctx.fillStyle = "#111"; upright(i + 1, p.x + 15 * u, p.y - 13 * u);
  });
}
function paintAll(now) {
  dirty = false;
  if (!V.scene || V.step === 1) return;
  if (V.playing) {
    if (last && now - last < 12) return request();
    V.frame += Math.min(now - (last || now), 100) / 1000 * V.scene.fps * V.speed;
    if (V.frame >= V.scene.frames) { V.frame = V.scene.frames; V.playing = false; }
    window.onTick(); request();
  }
  last = V.playing ? now : 0;
  if (V.solid && V.step >= 3) V.solid.paint3d(); else render(canvas.width, canvas.height, devicePixelRatio || 1);
}
// El mapa no cambia mientras corre el tiempo: se dibuja una vez por encuadre
let layer = null, layerKey = [];
function drawLayer(w, h) {
  const at = ctx.getTransform(), key = [V.paths, w, h, at.a, at.b, at.e, at.f];
  if (!layer || key.some((x, i) => x !== layerKey[i])) {
    const screen = ctx; layerKey = key; layer ||= document.createElement("canvas"); layer.width = w; layer.height = h;
    ctx = layer.getContext("2d"); ctx.setTransform(at);
    try { drawMap(1); } finally { ctx = screen; }
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(layer, 0, 0); ctx.setTransform(at);
}
function render(w, h, d) {
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.fillStyle = "#0b0d0e"; ctx.fillRect(0, 0, w, h);
  const c = Math.cos(V.tilt) * V.z * d, s = Math.sin(V.tilt) * V.z * d;
  ctx.setTransform(c, s, -s, c, V.ox * d, V.oy * d);
  const map = V.step >= 3 && V.back === "map" && V.paths;
  if (map) drawLayer(w, h); else ctx.drawImage(V.photo, 0, 0);
  if (V.step === 2 && V.over && V.mode !== "zones") drawGuide(V.over);
  if (V.step === 2) drawZones();
  drawLines(false);
  if (V.step >= 3) drawVehicles();
  drawLines(true);
  if (V.step === 2 && V.mode === "points") drawPoints();
}

const at = e => { const r = $("board").getBoundingClientRect(); return swing((e.clientX - r.left - V.ox) / V.z, (e.clientY - r.top - V.oy) / V.z, -V.tilt); };
let drag = null;
canvas.onpointerdown = e => { drag = {x: e.clientX, y: e.clientY, ox: V.ox, oy: V.oy, moved: false, map: window.grabMap(e)}; canvas.setPointerCapture(e.pointerId); };
canvas.onpointermove = e => {
  if (!drag) return;
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
  if (Math.hypot(dx, dy) > 5) drag.moved = true;
  if (drag.moved && drag.map) return window.moveMap(drag.map, dx / V.z, dy / V.z);
  if (drag.moved) { V.ox = drag.ox + dx; V.oy = drag.oy + dy; request(); }
};
canvas.onpointerup = e => { const was = drag; drag = null; if (!was) return; if (!was.moved) window.onBoardClick(...at(e)); else if (was.map) window.saveMap(); };
canvas.onpointercancel = () => drag = null;
canvas.addEventListener("wheel", e => {
  e.preventDefault();
  const [x, y] = at(e), next = Math.max(.3, Math.min(12, V.z * Math.exp(-e.deltaY * .002)));
  const [sx, sy] = swing(x, y); V.ox += sx * (V.z - next); V.oy += sy * (V.z - next); V.z = next; request();
}, {passive: false});
new ResizeObserver(resize).observe($("board"));

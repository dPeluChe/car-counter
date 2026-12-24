// Vista 3D del visor. Usa la misma escena, reloj y filtros que la 2D; el suelo son píxeles del video por metros.
import * as THREE from "three";
import {OrbitControls} from "three/addons/controls/OrbitControls.js";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {MODELS, ROOF, chip, geometryOf, kindOf, monument, signalPole} from "./viewer_models.js";

const solid = $("solid"), renderer = new THREE.WebGLRenderer({canvas: solid, antialias: true});
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
const world = new THREE.Scene(), camera = new THREE.PerspectiveCamera(42, 1, 1, 3000), orbit = new OrbitControls(camera, solid);
world.background = new THREE.Color(0xcfe0ea); world.fog = new THREE.Fog(0xcfe0ea, 450, 1100);
orbit.maxPolarAngle = 1.5; orbit.minDistance = 8; orbit.maxDistance = 700; orbit.addEventListener("change", request);
const sun = new THREE.DirectionalLight(0xfff4e0, 2.3);
sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .15;
world.add(sun, sun.target, new THREE.HemisphereLight(0xe8f2fa, 0x77806f, 1.5));

const paint = new THREE.MeshLambertMaterial({vertexColors: true, flatShading: true});
const geometries = Object.fromEntries(Object.keys(MODELS).map(kind => [kind, geometryOf(kind)]));
geometries.chip = chip();
geometries.pole = signalPole().scale(1.8, 1.8, 1.8); geometries.bulb = new THREE.SphereGeometry(1, 12, 8);
const pose = new THREE.Matrix4(), place = new THREE.Vector3(), spin = new THREE.Quaternion(), size = new THREE.Vector3(), UP = new THREE.Vector3(0, 1, 0), tone = new THREE.Color(), FADE = new THREE.Color(0xaeb6bc);
let built = null, group = null, fleet = {}, meters = 1, center = [0, 0], trail = null, trailKey = null, chips = null, beacon = null, followed = null, bulbs = [];

const ground = (x, y, h = 0) => new THREE.Vector3((x - center[0]) * meters, h, (y - center[1]) * meters);
const add = (geometry, material, shadow = true) => { const m = new THREE.Mesh(geometry, material); m.castShadow = shadow; m.receiveShadow = true; group.add(m); return m; };

function sheet(texture, x, y, w, h, level) {
  texture.colorSpace = THREE.SRGBColorSpace; texture.anisotropy = 8;
  const m = add(new THREE.PlaneGeometry(w * meters, h * meters).rotateX(-Math.PI / 2), new THREE.MeshLambertMaterial({map: texture}), false);
  m.position.copy(ground(x + w / 2, y + h / 2, level));
}
// El mapa 2D se dibuja una vez en un lienzo aparte y se usa como suelo
function mapSheet() {
  const [w, h] = V.scene.size, paper = document.createElement("canvas"), screen = ctx, zoom = V.z, fit = 4096 / (2 * w);
  paper.width = 4096; paper.height = Math.round(2 * h * fit);
  ctx = paper.getContext("2d"); V.z = 1.1; ctx.setTransform(fit, 0, 0, fit, w / 2 * fit, h / 2 * fit);
  try { drawMap(1); } finally { ctx = screen; V.z = zoom; }
  sheet(new THREE.CanvasTexture(paper), -w / 2, -h / 2, 2 * w, 2 * h, 0);
}
function disc(paper, text, fill) {
  const c = paper.getContext("2d"); c.clearRect(0, 0, 128, 128);
  c.beginPath(); c.arc(64, 64, 56, 0, 7); c.fillStyle = fill; c.fill(); c.lineWidth = 7; c.strokeStyle = "#111"; c.stroke();
  c.fillStyle = "#111"; c.font = "700 52px system-ui"; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText(text, 64, 68);
}
function label(text, fill) {
  const paper = Object.assign(document.createElement("canvas"), {width: 128, height: 128}); disc(paper, text, fill);
  const map = new THREE.CanvasTexture(paper); map.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({map, sizeAttenuation: false})); s.scale.setScalar(.042); return s;
}
function buildings() {
  const material = new THREE.MeshLambertMaterial({color: 0xe2ddd4, flatShading: true, ...(V.back === "photo" && {transparent: true, opacity: .45, depthWrite: false})});
  const parts = [];
  for (const {tags, line} of V.place.ways) {
    if (!tags.building || line.length < 4) continue;
    const shape = new THREE.Shape(line.slice(0, -1).map(p => { const q = ground(...toPixel(...p)); return new THREE.Vector2(q.x, -q.z); }));
    const high = parseFloat(tags.height) || 3.2 * parseFloat(tags["building:levels"]) || 7;
    parts.push(new THREE.ExtrudeGeometry(shape, {depth: high, bevelEnabled: false}).rotateX(-Math.PI / 2));
  }
  if (parts.length) add(mergeGeometries(parts), material); parts.forEach(g => g.dispose());
}
function free(object) { object.traverse(o => { if (!Object.values(geometries).includes(o.geometry)) o.geometry?.dispose(); if (o.material && o.material !== paint) { o.material.map?.dispose(); o.material.dispose(); } o.dispose?.(); }); }

// Señal del vehículo activo: aro en la ficha, aro en el piso y haz de luz
function beam() {
  const lit = (geometry, opacity = 1) => { const m = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({color: NEON, transparent: true, opacity, depthWrite: opacity === 1, side: THREE.DoubleSide, toneMapped: false})); m.renderOrder = 2; return m; };
  const g = new THREE.Group();
  g.ring = lit(new THREE.TorusGeometry(1.3, .14, 6, 6).rotateX(Math.PI / 2).rotateY(Math.PI / 6));
  g.light = lit(new THREE.CylinderGeometry(.95, .55, 9, 6, 1, true).translate(0, 4.6, 0), .38);
  g.floor = lit(new THREE.RingGeometry(.86, 1, 40).rotateX(-Math.PI / 2));
  g.add(g.ring, g.light, g.floor); return g;
}
function rebuild() {
  if (group) { world.remove(group); free(group); }
  group = new THREE.Group(); world.add(group); trail = null; trailKey = null;
  meters = V.place.georef?.meters_per_pixel || firstScale();
  center = marksCenter();
  const [w, h] = V.scene.size;
  const far = add(new THREE.PlaneGeometry(4000, 4000).rotateX(-Math.PI / 2), new THREE.MeshLambertMaterial({color: 0xdfe2dc}), false); far.position.y = -.1;
  if (V.paths) mapSheet();
  if (V.back === "photo" || !V.paths) sheet(new THREE.Texture(V.photo), 0, 0, w, h, .04);
  group.traverse(o => { if (o.material?.map) o.material.map.needsUpdate = true; });
  if (V.paths && V.buildings) buildings();
  if (V.paths) for (const m of V.place.monuments || []) add(monument(), paint).position.copy(ground(...toPixel(m.lat, m.lon)));
  bulbs = [];
  for (const m of V.scene.marks) {
    const [a, b] = m.line.map(p => ground(...p, .12)), bar = add(new THREE.BoxGeometry(a.distanceTo(b), .12, .5), new THREE.MeshBasicMaterial({color: color(m.street)}), false);
    bar.position.copy(a).add(b).multiplyScalar(.5); bar.rotation.y = -Math.atan2(b.z - a.z, b.x - a.x);
    const s = label(m.kind + m.street, color(m.street)); s.position.copy(bar.position).setY(6); group.add(s);
    if (m.kind === "O") addSignal(m, a, b);
  }
  fleet = {};
  for (const v of V.scene.vehicles) (fleet[kindOf(v, meters)] ||= []).push(v);
  for (const kind of Object.keys(fleet)) {
    const mesh = new THREE.InstancedMesh(geometries[kind], paint, fleet[kind].length);
    mesh.castShadow = mesh.receiveShadow = true; mesh.frustumCulled = false; mesh.setColorAt(0, tone); group.add(mesh); fleet[kind].mesh = mesh;
  }
  chips = new THREE.InstancedMesh(geometries.chip, paint, V.scene.vehicles.length);
  chips.frustumCulled = false; chips.setColorAt(0, tone); group.add(chips);
  beacon = beam(); group.add(beacon);
  const span = 125; Object.assign(sun.shadow.camera, {left: -span, right: span, top: span, bottom: -span, near: 10, far: 500}); sun.shadow.camera.updateProjectionMatrix(); sun.position.set(90, 170, 70);
}

function moveFleet() {
  const shown = new Set(V.shown); let marked = 0; chips.userData.now = []; beacon.visible = false;
  for (const [kind, list] of Object.entries(fleet)) {
    const model = MODELS[kind], clamp = (v, low, high) => Math.min(high, Math.max(low, v)), now = list.mesh.userData.now = [], [ahead, roof, grow] = ROOF[kind];
    for (const v of list) {
      const p = shown.has(v) && spot(v, V.frame); if (!p) continue;
      const long = clamp(v.length * meters / model.length, .85, 1.3), wide = clamp(v.width * meters / model.width, .9, 1.15);
      pose.compose(place.copy(ground(p[0], p[1], .06)), spin.setFromAxisAngle(UP, -p[2]), size.set(long, (long + wide) / 2, wide));
      const on = picked(v) || V.traced.has(v.id), n = now.push(v) - 1;
      list.mesh.setMatrixAt(n, pose); tone.set(tint(v, V.frame)); if (!V.follow && !on) tone.lerp(FADE, .8);
      list.mesh.setColorAt(n, tone);
      const active = v.id === V.chosen;
      if (active) { beacon.floor.position.copy(place).setY(.3); beacon.floor.quaternion.copy(spin); beacon.floor.scale.set(model.length * long / 2 + 1.1, 1, model.width * wide / 2 + 1); }
      const street = (V.follow || on) && cameFrom(v); if (!street && !active) continue;
      place.x += Math.cos(p[2]) * ahead * long; place.z += Math.sin(p[2]) * ahead * long; place.y += roof * (long + wide) / 2;
      if (active) { beacon.visible = true; beacon.light.visible = !V.follow; for (const m of [beacon.ring, beacon.light]) { m.position.copy(place); m.position.y += .1; m.quaternion.copy(spin); m.scale.setScalar(grow); } }
      if (!street) continue;
      pose.compose(place, spin, size.setScalar(V.traced.has(v.id) ? grow * 1.35 : grow));
      chips.setMatrixAt(marked, pose); chips.setColorAt(marked, tone.set(color(street))); chips.userData.now[marked++] = v;
    }
    list.mesh.count = now.length; list.mesh.instanceMatrix.needsUpdate = list.mesh.instanceColor.needsUpdate = true;
  }
  chips.count = marked; chips.instanceMatrix.needsUpdate = chips.instanceColor.needsUpdate = true;
}
// Cinta sobre el pavimento; las líneas de WebGL miden siempre un píxel
function ribbon(points, wide, tone, opacity, level) {
  const flat = [], order = [], pts = points.map(p => ground(...p, level));
  pts.forEach((p, i) => {
    const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)], long = Math.hypot(b.x - a.x, b.z - a.z) || 1, x = -(b.z - a.z) / long * wide / 2, z = (b.x - a.x) / long * wide / 2;
    flat.push(p.x + x, p.y, p.z + z, p.x - x, p.y, p.z - z);
    if (i) order.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i - 1, 2 * i + 1, 2 * i);
  });
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(flat, 3)); g.setIndex(order);
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({color: tone, opacity, transparent: true, depthWrite: false, side: THREE.DoubleSide}));
  m.frustumCulled = false; m.renderOrder = level; trail.add(m); return m;
}
function drawTrails() {
  const wanted = V.shown.filter(v => V.traced.has(v.id) || (V.cell && picked(v))), key = wanted.map(v => v.id + (V.traced.has(v.id) ? "*" : "")).join();
  if (key !== trailKey) {
    trailKey = key; if (trail) { group.remove(trail); free(trail); }
    trail = new THREE.Group(); group.add(trail);
    for (const v of wanted) {
      const way = trailOf(v); if (way.points.length < 2) continue;
      if (!V.traced.has(v.id)) { ribbon(way.points, .45, trailColor(v), .6, .2); continue; }
      ribbon(way.points, 1.5, trailColor(v), .35, .2); ribbon(way.points, 1.1, trailColor(v), 1, .24).userData.way = way;
    }
  }
  for (const m of trail.children) if (m.userData.way) m.geometry.setDrawRange(0, 6 * travelled(m.userData.way));
}
function addSignal(mark, a, b) {
  const out = b.clone().sub(a).setLength(2), pole = add(geometries.pole, paint);
  const bulb = add(geometries.bulb, new THREE.MeshBasicMaterial({toneMapped: false}), false), count = label("", "#111");
  pole.position.copy(b).add(out).setY(0); bulb.position.copy(pole.position).setY(8.8);
  count.position.copy(bulb.position); count.center.set(.5, -.15); count.scale.setScalar(.036); group.add(count);
  bulbs.push({mark, pole, bulb, count});
}
function drawLights() {
  for (const {mark, pole, bulb, count} of bulbs) {
    const lit = lightOf(mark), text = String(lit?.left ?? ""), key = text + lit?.tone;
    pole.visible = bulb.visible = !!lit; count.visible = !!text;
    if (lit) bulb.material.color.set(lit.tone);
    if (!text || count.userData.key === key) continue;
    count.userData.key = key; disc(count.material.map.image, text, lit.tone); count.material.map.needsUpdate = true;
  }
}
function follow() {
  const v = V.follow && chosenOne(), p = v && spot(v, V.frame);
  if (!p) { followed = null; return; }
  const at = ground(p[0], p[1], 1.5), back = new THREE.Vector3(-Math.cos(p[2]), 0, -Math.sin(p[2]));
  if (followed !== v.id) { camera.position.copy(at).addScaledVector(back, 22).setY(12); followed = v.id; }
  else camera.position.add(at.clone().sub(orbit.target));
  orbit.target.copy(at);
}
export function look(from) {
  const drone = from === "drone"; orbit.target.set(0, 0, 0);
  camera.position.set(0, drone ? 125 : 235, drone ? 125 : .1); orbit.update(); request();
}
function draw() {
  const now = [V.scene, V.place, V.paths, V.back, V.buildings];
  if (!built || now.some((x, i) => x !== built[i])) { const fresh = !built || built[0] !== V.scene; built = now; rebuild(); if (fresh) look("drone"); }
  moveFleet(); drawTrails(); drawLights(); follow(); orbit.update(); renderer.render(world, camera);
}
let sized = "";
export function render3d(w, h, d) {
  const key = [w, h, d].join();
  if (key !== sized) { sized = key; renderer.setPixelRatio(d); renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  draw(); return solid;
}
// Toma para la portada: sin mover la cámara de quien está viendo
export function snapshot(w, h) {
  render3d(w, h, 1);
  const from = camera.position.clone(), to = orbit.target.clone();
  camera.position.set(-20, 74, 126); orbit.target.set(0, 0, 6); orbit.update(); draw();
  camera.position.copy(from); orbit.target.copy(to); orbit.update(); return solid;
}
export function paint3d() {
  const r = $("board").getBoundingClientRect(); render3d(r.width, r.height, Math.min(devicePixelRatio || 1, 1.5));
}

let down = null; const ray = new THREE.Raycaster(), floor = new THREE.Plane(UP, 0);
solid.addEventListener("pointerdown", e => down = [e.clientX, e.clientY]);
solid.addEventListener("pointerup", e => {
  if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
  const r = solid.getBoundingClientRect(), hit = new THREE.Vector3();
  ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), camera);
  // Primero el vehículo bajo el cursor; el piso solo sirve cuando se ve muy de lejos
  const bodies = [...Object.values(fleet).map(list => list.mesh), chips]; for (const m of bodies) m.boundingSphere = null;
  const [first] = ray.intersectObjects(bodies, false);
  if (first) return window.onVehicleClick(first.object.userData.now[first.instanceId]);
  if (ray.ray.intersectPlane(floor, hit)) window.onBoardClick(hit.x / meters + center[0], hit.z / meters + center[1]);
});

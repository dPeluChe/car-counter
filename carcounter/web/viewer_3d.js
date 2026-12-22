// Vista 3D del visor. Usa la misma escena, reloj y filtros que la 2D; el suelo son píxeles del video por metros.
import * as THREE from "three";
import {OrbitControls} from "three/addons/controls/OrbitControls.js";
import {MODELS, geometryOf, kindOf, monument} from "./viewer_models.js";

const solid = $("solid"), renderer = new THREE.WebGLRenderer({canvas: solid, antialias: true, preserveDrawingBuffer: true});
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
const world = new THREE.Scene(), camera = new THREE.PerspectiveCamera(42, 1, 1, 3000), orbit = new OrbitControls(camera, solid);
world.background = new THREE.Color(0xcfe0ea); world.fog = new THREE.Fog(0xcfe0ea, 450, 1100);
orbit.maxPolarAngle = 1.5; orbit.minDistance = 8; orbit.maxDistance = 700; orbit.addEventListener("change", request);
const sun = new THREE.DirectionalLight(0xfff4e0, 2.3);
sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .15;
world.add(sun, sun.target, new THREE.HemisphereLight(0xe8f2fa, 0x77806f, 1.5));

const paint = new THREE.MeshLambertMaterial({vertexColors: true, flatShading: true});
const geometries = Object.fromEntries(Object.keys(MODELS).map(kind => [kind, geometryOf(kind)]));
const cone = new THREE.ConeGeometry(1.35, 1.9, 3).rotateX(Math.PI), TOPS = {car: 1.5, pickup: 1.9, truck: 3.3, bus: 3.5, bike: 1.9};
const pose = new THREE.Matrix4(), place = new THREE.Vector3(), spin = new THREE.Quaternion(), size = new THREE.Vector3(), UP = new THREE.Vector3(0, 1, 0), tone = new THREE.Color(), FADE = new THREE.Color(0xaeb6bc);
let built = null, group = null, fleet = {}, meters = 1, center = [0, 0], trail = null, trailKey = "", arrows = null, followed = null;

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
function label(text, fill) {
  const paper = Object.assign(document.createElement("canvas"), {width: 128, height: 128}), c = paper.getContext("2d");
  c.beginPath(); c.arc(64, 64, 56, 0, 7); c.fillStyle = fill; c.fill(); c.lineWidth = 7; c.strokeStyle = "#111"; c.stroke();
  c.fillStyle = "#111"; c.font = "700 52px system-ui"; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText(text, 64, 68);
  const map = new THREE.CanvasTexture(paper); map.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({map, sizeAttenuation: false})); s.scale.setScalar(.042); return s;
}
function buildings() {
  const material = new THREE.MeshLambertMaterial({color: 0xe2ddd4, flatShading: true, ...(V.back === "photo" && {transparent: true, opacity: .45, depthWrite: false})});
  for (const {tags, line} of V.place.ways) {
    if (!tags.building || line.length < 4) continue;
    const shape = new THREE.Shape(line.slice(0, -1).map(p => { const q = ground(...toPixel(...p)); return new THREE.Vector2(q.x, -q.z); }));
    const high = parseFloat(tags.height) || 3.2 * parseFloat(tags["building:levels"]) || 7;
    add(new THREE.ExtrudeGeometry(shape, {depth: high, bevelEnabled: false}).rotateX(-Math.PI / 2), material);
  }
}
function free(object) { object.traverse(o => { if (!Object.values(geometries).includes(o.geometry)) { if (o.geometry !== cone) o.geometry?.dispose(); } if (o.material && o.material !== paint) { o.material.map?.dispose(); o.material.dispose(); } o.dispose?.(); }); }

function rebuild() {
  if (group) { world.remove(group); free(group); }
  group = new THREE.Group(); world.add(group); trail = null; trailKey = "";
  meters = V.place.georef?.meters_per_pixel || firstScale();
  const pts = V.scene.marks.flatMap(m => m.line), mean = i => pts.length ? pts.reduce((n, p) => n + p[i], 0) / pts.length : V.scene.size[i] / 2;
  center = [mean(0), mean(1)];
  const [w, h] = V.scene.size;
  const far = add(new THREE.PlaneGeometry(4000, 4000).rotateX(-Math.PI / 2), new THREE.MeshLambertMaterial({color: 0xdfe2dc}), false); far.position.y = -.1;
  if (V.paths) mapSheet();
  if (V.back === "photo" || !V.paths) sheet(new THREE.Texture(V.photo), 0, 0, w, h, .04);
  group.traverse(o => { if (o.material?.map) o.material.map.needsUpdate = true; });
  if (V.paths && V.buildings) buildings();
  if (V.paths) for (const m of V.place.monuments || []) add(monument(), paint).position.copy(ground(...toPixel(m.lat, m.lon)));
  for (const m of V.scene.marks) {
    const [a, b] = m.line.map(p => ground(...p, .12)), bar = add(new THREE.BoxGeometry(a.distanceTo(b), .12, .5), new THREE.MeshBasicMaterial({color: color(m.street)}), false);
    bar.position.copy(a).add(b).multiplyScalar(.5); bar.rotation.y = -Math.atan2(b.z - a.z, b.x - a.x);
    const s = label(m.kind + m.street, color(m.street)); s.position.copy(bar.position).setY(6); group.add(s);
  }
  fleet = {};
  for (const v of V.scene.vehicles) (fleet[kindOf(v, meters)] ||= []).push(v);
  for (const kind of Object.keys(fleet)) {
    const mesh = new THREE.InstancedMesh(geometries[kind], paint, fleet[kind].length);
    mesh.castShadow = mesh.receiveShadow = true; mesh.frustumCulled = false; mesh.setColorAt(0, tone); group.add(mesh); fleet[kind].mesh = mesh;
  }
  arrows = new THREE.InstancedMesh(cone, new THREE.MeshBasicMaterial(), V.scene.vehicles.length);
  arrows.frustumCulled = false; arrows.setColorAt(0, tone); group.add(arrows);
  const span = 125; Object.assign(sun.shadow.camera, {left: -span, right: span, top: span, bottom: -span, near: 10, far: 500}); sun.shadow.camera.updateProjectionMatrix(); sun.position.set(90, 170, 70);
}

function moveFleet() {
  const shown = new Set(V.shown); let marked = 0;
  for (const [kind, list] of Object.entries(fleet)) {
    const model = MODELS[kind], clamp = (v, low, high) => Math.min(high, Math.max(low, v)); let n = 0;
    for (const v of list) {
      const p = shown.has(v) && spot(v, V.frame); if (!p) continue;
      const long = clamp(v.length * meters / model.length, .85, 1.3), wide = clamp(v.width * meters / model.width, .9, 1.15);
      pose.compose(place.copy(ground(p[0], p[1], .06)), spin.setFromAxisAngle(UP, -p[2]), size.set(long, (long + wide) / 2, wide));
      list.mesh.setMatrixAt(n, pose); tone.set(tint(v, V.frame)); if (!V.follow && !picked(v)) tone.lerp(FADE, .8);
      list.mesh.setColorAt(n++, tone);
      const street = (V.follow || picked(v)) && cameFrom(v); if (!street) continue;
      pose.compose(place.setY(TOPS[kind] * (long + wide) / 2 + 1.3), spin.identity(), size.setScalar(1));
      arrows.setMatrixAt(marked, pose); arrows.setColorAt(marked++, tone.set(color(street)));
    }
    list.mesh.count = n; list.mesh.instanceMatrix.needsUpdate = list.mesh.instanceColor.needsUpdate = true;
  }
  arrows.count = marked; arrows.instanceMatrix.needsUpdate = arrows.instanceColor.needsUpdate = true;
}
function drawTrails() {
  const key = JSON.stringify([V.cell, V.chosen, V.kinds]); if (key === trailKey) return; trailKey = key;
  if (trail) { group.remove(trail); free(trail); trail = null; }
  if (!V.cell && !V.chosen) return;
  trail = new THREE.Group(); group.add(trail);
  for (const v of V.shown.filter(picked)) {
    const t = trip(v), stop = t ? t.out || t.end : Infinity, pts = [];
    for (let i = 0, f = v.start; i < v.path.length; i += 3, f += V.scene.step) if (f >= (t?.in || 0) && f <= stop) pts.push(ground(v.path[i] / 10, v.path[i + 1] / 10, .35));
    if (pts.length > 1) trail.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({color: t ? color(streetOf(t.origin)) : GRAY})));
  }
}
function follow() {
  const v = V.follow && V.scene.vehicles.find(q => q.id === V.chosen), p = v && spot(v, V.frame);
  if (!p) { followed = null; return; }
  const at = ground(p[0], p[1], 1.5), back = new THREE.Vector3(-Math.cos(p[2]), 0, -Math.sin(p[2]));
  if (followed !== v.id) { camera.position.copy(at).addScaledVector(back, 22).setY(12); followed = v.id; }
  else camera.position.add(at.clone().sub(orbit.target));
  orbit.target.copy(at);
}
export function look(from) {
  const drone = from === "drone"; V.follow = false; orbit.target.set(0, 0, 0);
  camera.position.set(0, drone ? 125 : 235, drone ? 125 : .1); orbit.update(); request();
}
function draw() {
  const now = [V.scene, V.place, V.paths, V.back, V.buildings];
  if (!built || now.some((x, i) => x !== built[i])) { const fresh = !built || built[0] !== V.scene; built = now; rebuild(); if (fresh) look("drone"); }
  moveFleet(); drawTrails(); follow(); orbit.update(); renderer.render(world, camera);
}
export function render3d(w, h, d) {
  renderer.setPixelRatio(d); renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); draw(); return solid;
}
let sized = "";
export function paint3d() {
  const r = $("board").getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 1.5), key = [r.width, r.height, d].join();
  if (key === sized) return draw();
  sized = key; render3d(r.width, r.height, d);
}
export const forgetSize = () => { sized = ""; };

let down = null; const ray = new THREE.Raycaster(), floor = new THREE.Plane(UP, 0);
solid.addEventListener("pointerdown", e => down = [e.clientX, e.clientY]);
solid.addEventListener("pointerup", e => {
  if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
  const r = solid.getBoundingClientRect(), hit = new THREE.Vector3();
  ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), camera);
  if (ray.ray.intersectPlane(floor, hit)) window.onBoardClick(hit.x / meters + center[0], hit.z / meters + center[1]);
});
export const stats = () => ({...renderer.info.render});

// Modelos low poly con el frente hacia +x. El blanco toma el color del vehículo; lo demás ya viene pintado.
import * as THREE from "three";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";

const PAINT = 0xffffff, GLASS = 0x1b2733, RUBBER = 0x17191b, LAMP = 0xfff3c4, BRAKE = 0xb3202a, STEEL = 0x8f979e;

function part(geometry, tone, x, y, z) {
  const g = geometry.index ? geometry.toNonIndexed() : geometry, c = new THREE.Color(tone), n = g.attributes.position.count;
  g.translate(x, y, z); g.deleteAttribute("uv");
  g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(n * 3).map((_, i) => [c.r, c.g, c.b][i % 3]), 3));
  return g;
}
const box = (tone, l, h, w, x, y, z = 0) => part(new THREE.BoxGeometry(l, h, w), tone, x, y, z);
// Caja con el techo más corto que la base: parabrisas y medallón inclinados
function cabin(tone, l, h, w, x, y, front, back, side) {
  const g = new THREE.BoxGeometry(l, h, w), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) if (p.getY(i) > 0) { p.setX(i, p.getX(i) > 0 ? l / 2 - front : -l / 2 + back); p.setZ(i, p.getZ(i) * side); }
  return part(g, tone, x, y, 0);
}
const wheel = (r, w, x, z) => part(new THREE.CylinderGeometry(r, r, w, 10).rotateX(Math.PI / 2), RUBBER, x, r, z);
const wheels = (r, axles, half) => axles.flatMap(x => [wheel(r, .24, x, half), wheel(r, .24, x, -half)]);
const lamps = (front, back, y, half) => [half, -half].flatMap(z => [box(LAMP, .06, .16, .36, front, y, z), box(BRAKE, .06, .16, .36, back, y, z)]);
const build = parts => { const g = mergeGeometries(parts); g.computeVertexNormals(); return g; };

export const MODELS = {
  car: {length: 4.5, width: 1.8, parts: () => [box(PAINT, 4.5, .62, 1.8, 0, .62), cabin(GLASS, 2.6, .52, 1.62, -.2, 1.18, .75, .5, .84), box(PAINT, 1.4, .06, 1.38, -.32, 1.46),
    ...wheels(.33, [1.4, -1.4], .82), ...lamps(2.25, -2.25, .72, .62)]},
  pickup: {length: 5.3, width: 1.95, parts: () => [box(PAINT, 5.3, .7, 1.95, 0, .82), cabin(GLASS, 2.1, .66, 1.76, .35, 1.5, .6, .2, .86), box(PAINT, 1.35, .07, 1.52, .15, 1.86),
    box(0x24282c, 1.75, .05, 1.6, -1.65, 1.19), box(PAINT, 1.9, .28, .1, -1.65, 1.3, .9), box(PAINT, 1.9, .28, .1, -1.65, 1.3, -.9), ...wheels(.42, [1.65, -1.65], .88), ...lamps(2.65, -2.65, .95, .68)]},
  truck: {length: 7.6, width: 2.35, parts: () => [box(0x2b3035, 7.4, .35, 2, 0, .75), box(PAINT, 1.8, 1.7, 2.2, 2.85, 1.75), box(GLASS, .08, .75, 1.95, 3.76, 2.15), box(GLASS, .9, .6, 2.24, 3.05, 2.2),
    box(0xe6e9eb, 5.3, 2.3, 2.35, -1.05, 2.1), ...wheels(.5, [2.7, -1.6, -2.7], 1), ...lamps(3.78, -3.72, 1, .85)]},
  bus: {length: 11.5, width: 2.55, parts: () => [box(PAINT, 11.5, 2.5, 2.55, 0, 1.75), box(GLASS, 10.4, .85, 2.6, -.25, 2.15), box(GLASS, .08, 1.3, 2.3, 5.76, 2), box(0xf1f3f4, 11.3, .14, 2.4, 0, 3.07),
    box(STEEL, 2.4, .28, 1.5, -2, 3.26), ...wheels(.5, [3.7, -3.4], 1.1), ...lamps(5.78, -5.78, .95, .9)]},
  bike: {length: 2.1, width: .8, parts: () => [wheel(.32, .14, .75, 0), wheel(.32, .14, -.75, 0), box(PAINT, 1.05, .32, .32, .05, .72), box(GLASS, .75, .12, .3, -.4, .92), box(STEEL, .08, .08, .8, .55, 1.08),
    box(PAINT, .34, .62, .48, -.25, 1.25), part(new THREE.IcosahedronGeometry(.17, 0), PAINT, -.15, 1.72, 0), box(LAMP, .06, .14, .16, .72, .88)]},
};
// Ficha hexagonal que se apoya en el techo: borde y centro del color de la entrada, aro oscuro
export const chip = () => build([[PAINT, .74, .14], [GLASS, .6, .16], [PAINT, .46, .18]].map(([tone, r, h]) => part(new THREE.CylinderGeometry(r, r * 1.05, h, 6), tone, 0, h / 2, 0)));
// Dónde va la ficha en cada modelo: hacia el frente, altura del techo y tamaño
export const ROOF = {car: [-.32, 1.49, 1], pickup: [.15, 1.9, 1], truck: [-1.05, 3.26, 1.5], bus: [1.6, 3.15, 1.6], bike: [-.2, 2, .6]};
export const geometryOf = kind => build(MODELS[kind].parts());

// Tipo aproximado: el sistema solo distingue ligero, pesado y dos ruedas; el resto sale del largo medido
export function kindOf(vehicle, meters) {
  if (vehicle.group === "dos_ruedas") return "bike";
  if (vehicle.group === "pesados") return vehicle.length * meters >= 9.5 ? "bus" : "truck";
  return vehicle.length * meters >= 5.2 ? "pickup" : "car";
}

export function monument() {
  const stone = 0xc9c2b4, bronze = 0x5f7a6c;
  return build([part(new THREE.CylinderGeometry(4, 4.6, 1.2, 12), stone, 0, .6, 0), part(new THREE.CylinderGeometry(1.9, 2.5, 6, 8), stone, 0, 4.2, 0),
    part(new THREE.ConeGeometry(1.7, 5.4, 8), bronze, 0, 9.9, 0), part(new THREE.CylinderGeometry(.75, .95, 2.2, 7), bronze, 0, 11.2, 0),
    part(new THREE.IcosahedronGeometry(.62, 1), bronze, 0, 13, 0), part(new THREE.ConeGeometry(.5, .9, 6), bronze, 0, 13.8, 0),
    part(new THREE.CylinderGeometry(.08, .08, 8.6, 6), bronze, 1.5, 11, .9), part(new THREE.CylinderGeometry(1.1, 1.1, .2, 12).rotateX(Math.PI / 2), bronze, -1.4, 9.4, 1.1)]);
}
// Poste de semáforo: el foco va aparte porque cambia de color
export const signalPole = () => build([box(0x3a4147, .18, 4.4, .18, 0, 2.2), box(0x22272b, .35, 1.3, .35, 0, 4.9), box(0x3a4147, .6, .15, .6, 0, .07)]);

// Reproductor por cuadros compartido. La copia para el navegador tiene FPS fijo: aquí vive la única conversión.
const frameTime = (frame, fps) => (frame - 0.5) / fps;
const frameAt = (seconds, fps, frames) => Math.max(1, Math.min(frames, Math.round(seconds * fps) + 1));
const frameClock = (frame, fps) => { const t = (frame - 1) / fps; return Math.floor(t / 60) + ":" + (t % 60).toFixed(1).padStart(4, "0"); };
function svgNode(parent, tag, attrs, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const name in attrs) node.setAttribute(name, attrs[name]);
  if (text != null) node.textContent = text;
  parent.append(node); return node;
}
// Solo avances reales: detenido, el movimiento de la cámara pintaría un garabato
function traced(points) {
  const out = [];
  for (const p of points) { const q = out[out.length - 1]; if (!q || Math.hypot(p[0] - q[0], p[1] - q[1]) >= 5) out.push(p); }
  return out.join(" ");
}
async function sendJson(path, body) {
  const res = await fetch(path, body && {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const out = await res.json();
  if (!res.ok) throw new Error(out.error || "No se pudo guardar");
  return out;
}

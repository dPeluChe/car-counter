// Etiquetas de ambulancia, vehículo oficial y taxi: las pone una persona y no cambian el conteo.
const TAG_LOOK = {ambulancia: ["A", "#ff5d5d"], oficial: ["P", "#6aa8ff"], taxi: ["T", "#ffd75e"]};
let looking = null;
const tagOf = v => V.tags?.[v.id];
async function loadTags() { const found = await sendJson("/api/tags" + query()); V.tags = found.tags; V.tagNames = found.names; }
const saveTag = guard(async (v, tag) => {
  say("Guardando la etiqueta...");
  const {tags, note} = await sendJson("/api/tag", {ref: flight.ref, run, id: v.id, tag});
  V.tags = tags; say(note || (tag ? "Etiqueta guardada con sus recortes del video." : "Etiqueta quitada.")); showResults(); drawCard(); request();
});
function tagRow(v) {
  const pick = node("select", {ariaLabel: "Tipo especial", onchange: e => saveTag(v, e.target.value)}, new Option("Ninguno", ""), ...Object.entries(V.tagNames || {}).map(([key, name]) => new Option(name, key)));
  pick.value = tagOf(v) || "";
  const look = node("button", {textContent: "Ver en el video", onclick: () => { looking = v.id; drawCard(); }}), rows = [node("div", {className: "tagRow"}, node("span", {textContent: "Tipo especial"}), pick, look)];
  if (looking === v.id) rows.push(node("img", {className: "look", alt: "Tres momentos del vehículo en el video", src: `/api/look${query()}&id=${v.id}`, onerror: e => e.target.replaceWith(node("p", {className: "dim", textContent: "No se pudo leer el video: revisa que el disco esté conectado."}))}), node("p", {className: "dim lookNote", textContent: "Tres momentos en el video; es el del centro."}));
  return rows;
}
// Letra sobre el vehículo: se lee sin depender del color
function drawTag(v, x, y) {
  const [letter, tone] = TAG_LOOK[tagOf(v)], u = 1 / V.z, [dx, dy] = swing(0, -20 * u, -V.tilt);
  ctx.beginPath(); ctx.arc(x + dx, y + dy, 9 * u, 0, 7); ctx.fillStyle = tone; ctx.fill(); ctx.strokeStyle = "#111"; ctx.lineWidth = 2 * u; ctx.stroke();
  ctx.fillStyle = "#111"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.font = `700 ${12 * u}px system-ui`; upright(letter, x + dx, y + dy);
}
function drawTagged() {
  const list = V.scene.vehicles.filter(v => tagOf(v) && inGroup(v)), box = $("tagged");
  if (!list.length) return box.replaceChildren(node("p", {className: "dim", textContent: "Todavía no hay ninguno. Haz clic en un vehículo y elige su tipo especial en la ficha."}));
  box.replaceChildren(...list.map(v => node("button", {className: "item", onclick: () => { V.traced.delete(v.id); trace(v); V.playing = false; V.frame = Math.max(1, v.trip?.in || v.start); window.onTick(); }},
    `${V.tagNames[tagOf(v)]}: ${v.trip ? `vehículo ${v.trip.number}` : "sin entrada registrada"}`, node("small", {textContent: v.trip ? `${streetName(v.trip.from)}${fateName(v.trip)}` : `Visto a los ${frameClock(v.start, V.scene.fps)}`}))));
}
$("special").onchange = e => { V.special = e.target.checked; showResults(); request(); };

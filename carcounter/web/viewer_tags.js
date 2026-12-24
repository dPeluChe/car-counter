// Etiquetas de ambulancia, vehículo oficial y taxi: las pone una persona y no cambian el conteo.
let looking = null;
const tagOf = v => V.tags[v.id];
const saveTag = guard(async (v, tag) => {
  say("Guardando la etiqueta...");
  const {tags, note} = await sendJson("/api/tag", {ref: flight.ref, run, id: v.id, tag});
  V.tags = tags; say(note || (tag ? "Etiqueta guardada con sus recortes del video." : "Etiqueta quitada.")); showResults(); drawCard(); request();
});
// Se conserva la misma imagen al redibujar la ficha: pedirla otra vez la haría parpadear
function openLook(url) {
  const failed = e => { e.target.replaceWith(node("p", {className: "dim", textContent: "No se pudo leer el video: revisa que el disco esté conectado."})); looking = null; };
  looking = {url, nodes: [node("img", {className: "look", alt: "Tres momentos del vehículo en el video", src: url, onerror: failed}), node("p", {className: "dim lookNote", textContent: "Tres momentos en el video; es el del centro."})]};
  drawCard();
}
function tagRow(v) {
  const url = `/api/look${query()}&id=${v.id}`, look = node("button", {textContent: "Ver en el video", onclick: () => openLook(url)});
  const pick = node("select", {ariaLabel: "Tipo especial", onchange: e => saveTag(v, e.target.value)}, new Option("Ninguno", ""), ...Object.entries(V.tagKinds).map(([key, [name]]) => new Option(name, key)));
  pick.value = tagOf(v) || "";
  return [node("div", {className: "tagRow"}, node("span", {textContent: "Tipo especial"}), pick, look), ...(looking?.url === url ? looking.nodes : [])];
}
// Letra sobre el vehículo: se lee sin depender del color
function drawTags() {
  const u = 1 / V.z; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.font = `700 ${12 * u}px system-ui`; ctx.strokeStyle = "#111"; ctx.lineWidth = 2 * u;
  for (const v of V.shown) {
    const p = tagOf(v) && spot(v, V.frame); if (!p) continue;
    const [, letter, tone] = V.tagKinds[tagOf(v)], y = p[1] - 20 * u;
    ctx.beginPath(); ctx.arc(p[0], y, 9 * u, 0, 7); ctx.fillStyle = tone; ctx.fill(); ctx.stroke(); ctx.fillStyle = "#111"; ctx.fillText(letter, p[0], y);
  }
}
function drawTagged() {
  const list = V.scene.vehicles.filter(v => tagOf(v) && inGroup(v)), box = $("tagged");
  if (!list.length) return box.replaceChildren(node("p", {className: "dim", textContent: "Todavía no hay ninguno. Haz clic en un vehículo y elige su tipo especial en la ficha."}));
  box.replaceChildren(...list.map(v => node("button", {className: "item", onclick: () => showTrip(v)},
    `${V.tagKinds[tagOf(v)][0]}: ${v.trip ? `vehículo ${v.trip.number}` : "sin entrada registrada"}`, node("small", {textContent: v.trip ? `${streetName(v.trip.from)}${fateName(v.trip)}` : `Visto a los ${frameClock(v.start, V.scene.fps)}`}))));
}
$("special").onchange = e => { V.special = e.target.checked; showResults(); request(); };

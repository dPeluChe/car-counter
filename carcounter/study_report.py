"""Reporte del estudio en un solo HTML: se edita en el navegador y se imprime a PDF."""
import base64
import json
import math
from datetime import datetime
from html import escape
from pathlib import Path
from statistics import mean

from carcounter import projects, vehicle_tags, viewer_data, viewer_scene
from carcounter.study_tally import GROUPS, tally
from carcounter.viewer_times import light_lengths

TEMPLATE = Path(__file__).resolve().parent / "web" / "report.html"
BRAND = TEMPLATE.parent / "brand"
NAMES = {"ligeros": "Ligeros", "pesados": "Pesados", "dos_ruedas": "Dos ruedas"}
MONTHS = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre").split()
# Los mismos colores por calle que el visor
PALETTE = ("#e69f00", "#56b4e9", "#009e73", "#f0e442", "#d55e00", "#cc79a7", "#0072b2", "#ffffff")
TOP_MOVES = 6


def data_uri(content, kind):
    return f"data:{kind};base64,{base64.b64encode(content).decode()}"


def load_brand(folder=BRAND):
    """Logotipo, colores y tipografías de quien firma el reporte."""
    brand = json.loads((folder / "brand.json").read_text(encoding="utf-8"))
    css = ":root{" + "".join(f"--{key}:{value};" for key, value in brand["colors"].items()) + "}"
    for family, key in (("Texto", "text_font"), ("Etiqueta", "label_font")):
        font = data_uri((folder / brand[key]).read_bytes(), "font/woff2")
        css += f"@font-face{{font-family:{family};src:url({font}) format('woff2');font-weight:100 900}}"
    link = f'<link rel="stylesheet" href="{escape(brand["font_link"])}">'
    return {**{key: brand[key] for key in ("name", "tagline", "contact", "legal")},
            "logo": (folder / brand["logo"]).read_text(encoding="utf-8"),
            "css": css, "link": link}


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def spoken(seconds):
    minutes, rest = divmod(math.floor(seconds + .5), 60)
    parts = [f"{minutes} min"] if minutes else []
    return " ".join(parts + ([f"{rest} s"] if rest or not minutes else []))


def share(part, whole):
    return f"{100 * part / whole if whole else 0:.0f}\N{NO-BREAK SPACE}%"


def badge(street, kind=""):
    return f'<b class="street" style="background:{PALETTE[(int(street) - 1) % len(PALETTE)]}">{kind}{street}</b>'


def named(street, names, kind=""):
    return f'<span class="name">{badge(street, kind)}<span>{names[street]}</span></span>'


def entries_rows(data, names):
    """Barra apilada por tipo y sus números en la misma fila."""
    totals = {street: sum(data["entries"][street, group] for group in GROUPS) for street in data["streets"]}
    most, rows = max([1, *totals.values()]), []
    for street in sorted(data["streets"], key=lambda key: -totals[key]):
        counts = [data["entries"][street, group] for group in GROUPS]
        bar = "".join(f'<i class="{group}" style="flex:{count}"></i>' for group, count in zip(GROUPS, counts) if count)
        rows.append(f'<tr><th>{named(street, names, "O")}</th>'
                    f'<td class="bar"><div style="width:{100 * totals[street] / most:.1f}%">{bar}</div></td>'
                    + "".join(f"<td>{count}</td>" for count in counts)
                    + f"<td><b>{totals[street]}</b></td><td>{share(totals[street], data['entered'])}</td></tr>")
    return "".join(rows) + ('<tr class="total"><th>Total</th><td></td>'
                            + "".join(f"<td>{data['groups'][group]}</td>" for group in GROUPS)
                            + f"<td><b>{data['entered']}</b></td><td>100 %</td></tr>")


def rhythm_rows(data, names):
    """Una fila de columnas por calle, todas a la misma escala."""
    most = max([1, *(max(counts) for counts in data["rhythm"].values())])
    rows = []
    for street in data["streets"]:
        counts = data["rhythm"][street]
        top = counts.index(max(counts))
        columns = "".join(f'<i><u style="height:{34 * count / most:.1f}px"></u>'
                          + (f"<em>{count}</em>" if index == top and count else "") + "</i>"
                          for index, count in enumerate(counts))
        rows.append(f'<div class="pace">{named(street, names, "O")}<div>{columns}</div></div>')
    bins = len(data["rhythm"][data["streets"][0]])
    every = max(1, round(bins / 5))
    marks = "".join(f"<i>{clock(index * data['step']) if index % every == 0 else ''}</i>" for index in range(bins))
    return "".join(rows) + f'<div class="pace axis"><span></span><div>{marks}</div></div>'


def matrix_rows(data, names):
    ends, cells = [*data["streets"], "lost", "open"], data["matrix"]
    most = max([1, *(cells[a, b] for a in data["streets"] for b in data["streets"])])
    head = "".join(f'<th>{badge(street, "D")}</th>' for street in data["streets"])
    rows = [f'<tr><th>Entrada \\ Salida</th>{head}<th>Revisión<br>manual</th><th>Sin salir</th><th>Total</th></tr>']
    for start in data["streets"]:
        line = ""
        for end in ends:
            count = cells[start, end]
            depth = count / most if end in data["streets"] else 0
            tone = f' style="background:rgb(47 111 228 / {.08 + .82 * depth:.2f});color:{"#fff" if depth > .6 else "inherit"}"'
            line += f'<td{tone if depth else ""}>{count or "<small>0</small>"}</td>'
        total = sum(cells[start, end] for end in ends)
        rows.append(f'<tr><th>{named(start, names, "O")}</th>{line}<td><b>{total}</b></td></tr>')
    sums = "".join(f"<td>{sum(cells[start, end] for start in data['streets'])}</td>" for end in ends)
    return "".join(rows) + f'<tr class="total"><th>Total</th>{sums}<td><b>{data["entered"]}</b></td></tr>'


def move_rows(data, names):
    return "".join(
        f'<tr><td>{named(start, names, "O")}</td><td>{named(end, names, "D")}</td><td><b>{count}</b></td>'
        f"<td>{share(count, data['exited'])}</td><td>{spoken(seconds)}</td></tr>"
        for start, end, count, seconds in data["moves"][:TOP_MOVES])


def time_rows(data, names, times):
    """Mejor, promedio y peor tiempo por entrada, con el ID del vehículo para buscarlo en el visor."""
    def told(trip):
        return f"{spoken(trip['seconds'])}<small>ID {trip['number']}</small>"
    rows = []
    for street, found in data["travel"].items():
        if not found:
            rows.append(f'<tr><th>{named(street, names, "O")}</th><td>0</td><td colspan="4">sin salidas identificadas</td></tr>')
            continue
        speeds = [times["vehicles"][trip["track"]]["average"] for trip in found if trip["track"] in times["vehicles"]]
        rows.append(f'<tr><th>{named(street, names, "O")}</th><td>{len(found)}</td><td>{told(found[0])}</td>'
                    f"<td><b>{spoken(mean(trip['seconds'] for trip in found))}</b></td><td>{told(found[-1])}</td>"
                    f"<td>{f'{math.floor(mean(speeds) + .5)} km/h' if speeds else 'sin dato'}</td></tr>")
    return "".join(rows)


def light_rows(data, names, times):
    def told(length):
        return "sin dato" if not length else ("" if length[1] else "más de ") + spoken(length[0])
    rows = []
    for street in data["streets"]:
        if not (phases := times["lights"].get(f"O{street}")):
            continue
        lengths = light_lengths(phases, data["fps"])
        bar = "".join(f'<i class="{state}" style="flex:{end - start}"></i>' for start, end, state, *_ in phases)
        rows.append(f'<tr><th>{named(street, names, "O")}</th><td class="light"><div>{bar}</div></td>'
                    f"<td>{told(lengths.get('green'))}</td><td>{told(lengths.get('red'))}</td></tr>")
    return "".join(rows)


def extremes(data, names):
    """Frase con el recorrido más corto y el más largo del tramo."""
    found = [(trip["seconds"], street) for street, trips in data["travel"].items() for trip in trips]
    if not found:
        return "Ningún vehículo completó su recorrido en este tramo."
    (short, first), (long, last) = min(found), max(found)
    return (f"El recorrido más rápido tardó {spoken(short)} y entró por {names[first]} (O{first}); "
            f"el más lento tardó {spoken(long)} y entró por {names[last]} (O{last}).")


def special_note(counts):
    """Párrafo con lo que identificó una persona; vacío si no etiquetó nada."""
    if not counts:
        return ""
    told = ", ".join(f"{name.lower()}: {count}" for name, count in counts)
    return f"<p data-edit>Vehículos especiales identificados por una persona sobre el video ({told}). Puede haber más sin identificar.</p>"


def fields(data, names, project, client, today, times):
    by_street = {street: sum(data["entries"][street, group] for group in GROUPS) for street in data["streets"]}
    busiest = max(data["streets"], key=by_street.get)
    move = data["moves"][0] if data["moves"] else None
    top = data["moves"][:TOP_MOVES]
    return {
        "site": escape(project["name"]), "client": escape(client),
        "address": escape((project.get("location") or {}).get("address") or ""),
        "date": f"{today.day} de {MONTHS[today.month - 1]} de {today.year}",
        "duration": spoken(data["seconds"]),
        "window": f"del {clock(data['start_seconds'])} al {clock(data['start_seconds'] + data['seconds'])} del video",
        "entered": data["entered"], "exited": data["exited"], "lost": data["lost"], "open": data["open"],
        "exited_share": share(data["exited"], data["entered"]), "lost_share": share(data["lost"], data["entered"]),
        "open_share": share(data["open"], data["entered"]),
        "busiest": f"{names[busiest]} (O{busiest})", "busiest_count": by_street[busiest],
        "busiest_share": share(by_street[busiest], data["entered"]),
        "move": f"de {names[move[0]]} (O{move[0]}) a {names[move[1]]} (D{move[1]})" if move else "sin movimientos completos",
        "move_count": move[2] if move else 0, "move_time": spoken(move[3]) if move else "sin dato",
        "top_count": len(top), "top_share": share(sum(row[2] for row in top), data["exited"]),
        "two_wheels": data["groups"]["dos_ruedas"],
        "light_share": share(data["groups"]["ligeros"], data["entered"]), "step": spoken(data["step"]),
        "entries_rows": entries_rows(data, names), "rhythm_rows": rhythm_rows(data, names),
        "time_rows": time_rows(data, names, times), "light_rows": light_rows(data, names, times),
        "extremes": extremes(data, names),
        "matrix_rows": matrix_rows(data, names), "move_rows": move_rows(data, names),
        "street_list": "".join(f"<li>{named(street, names)}</li>" for street in data["streets"]),
        "group_key": "".join(f'<span><i class="{group}"></i>{NAMES[group]}</span>' for group in GROUPS),
    }


def render(template, values):
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", str(value))
    if "{{" in template:
        raise ValueError("la plantilla del reporte pide un dato que no existe")
    return template


def build(ref, run, pictures, times, root=None, today=None):
    """Escribe el reporte en ``runs/<corrida>/reportes`` y devuelve su ruta. ``times`` sale de ``viewer_times.measure``."""
    missing = {"portada", "recorridos"} - set(pictures)
    if missing:
        raise ValueError("faltan las imágenes del reporte: genera el reporte desde el visor")
    folder = viewer_scene.run_folder(ref, run, root)
    package = json.loads((folder / viewer_scene.JOURNEYS).read_text(encoding="utf-8"))
    if not (package["run"].get("config_snapshot") or {}).get("street_marks"):
        raise ValueError("este análisis no tiene calles marcadas: márcalas y repite make analyze")
    project = projects.project_of(ref, root)[1]
    client_id = ref.split("/")[0]
    client = json.loads((projects.client_dir(client_id, root) / projects.CLIENT_FILE).read_text(encoding="utf-8"))
    data = tally(package)
    given, marked = viewer_data.load_place(ref, root)["streets"], package["run"]["config_snapshot"]["street_marks"]["streets"]
    names = {street: escape(given.get(street) or marked[street].strip() or f"Calle {street}") for street in data["streets"]}
    today = today or datetime.now()
    identity = load_brand()
    style = {"brand_css": identity["css"], "brand_link": identity["link"], "brand_logo": identity["logo"]}
    values = {**fields(data, names, project, client.get("name") or client_id, today, times), **style,
              "special": special_note(vehicle_tags.count(folder)),
              **{f"brand_{key}": escape(identity[key]) for key in ("name", "tagline", "contact", "legal")},
              **{f"image_{name}": data_uri(image, "image/jpeg") for name, image in pictures.items()}}
    target = folder / "reportes" / f"reporte-{today:%Y%m%d-%H%M%S}.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(render(TEMPLATE.read_text(encoding="utf-8"), values), encoding="utf-8")
    return target

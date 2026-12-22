"""Totales de un análisis a partir de recorridos.json: calles, tipos, matriz, tiempos y ritmo de entradas."""
from collections import Counter
from statistics import median

GROUPS = ("ligeros", "pesados", "dos_ruedas")


def trips(package):
    """Un renglón por vehículo admitido; ``fate`` es la calle de salida, "lost" o "open"."""
    streets = package["run"]["config_snapshot"]["street_marks"]["streets"]
    number = {str(name).strip() or f"Calle {key}": key for key, name in streets.items()}
    rows = []
    for journey in package["journeys"]:
        exit_name = journey["exit_destination"]
        fate = number[exit_name] if exit_name else "lost" if journey["end_reason"] == "track_lost" else "open"
        rows.append({"from": number[journey["access"]], "fate": fate, "group": journey["group"],
                     "in": journey["admission_frame"], "out": journey["exit_frame"] or None})
    return rows


def bin_seconds(seconds):
    """Intervalo legible para la duración: de unos 10 a 60 columnas."""
    return 15 if seconds <= 300 else 60 if seconds <= 3600 else 300


def tally(package):
    rows, run = trips(package), package["run"]
    fps, seconds = run["source_fps"], run["processed_frames"] / run["source_fps"]
    streets = sorted(run["config_snapshot"]["street_marks"]["streets"], key=int)
    step = bin_seconds(seconds)
    bins = max(1, round(seconds / step))
    rhythm = {street: [0] * bins for street in streets}
    travel = {}
    for row in rows:
        rhythm[row["from"]][min(bins - 1, int((row["in"] - 1) / fps // step))] += 1
        if row["out"]:
            travel.setdefault((row["from"], row["fate"]), []).append((row["out"] - row["in"]) / fps)
    fates = Counter(row["fate"] for row in rows)
    return {
        "streets": streets, "entered": len(rows), "lost": fates["lost"], "open": fates["open"],
        "exited": len(rows) - fates["lost"] - fates["open"], "seconds": seconds,
        "start_seconds": (run["start_frame"] - 1) / fps, "step": step, "rhythm": rhythm,
        "groups": Counter(row["group"] for row in rows),
        "entries": Counter((row["from"], row["group"]) for row in rows),
        "matrix": Counter((row["from"], row["fate"]) for row in rows),
        "moves": sorted(((start, end, len(times), median(times)) for (start, end), times in travel.items()),
                        key=lambda move: (-move[2], move[0], move[1])),
    }

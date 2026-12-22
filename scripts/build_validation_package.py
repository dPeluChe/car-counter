#!/usr/bin/env python3
"""Arma el paquete congelado de una entrada: corrida base, clip, plano, criterios y manifiesto.

Usa las líneas del perfil del vuelo y una caché ya grabada; nunca reemplaza un paquete.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter import projects
from carcounter.clip_cut import cut_clip
from carcounter.detection_cache import cache_metadata
from carcounter.annotation_store import GROUPS
from carcounter.evaluation_clip import package_clip
from carcounter.evaluation_manifests import plan_manifests
from carcounter.flight_workspace import exit_destinations, flight_profile, flight_video, require_flight
from carcounter.journey_provenance import sha256_file
from carcounter.paths import PROJECT_ROOT
from carcounter.street_marks import marked_exits

TOLERANCES = {"admision_antes_del_cruce_cuadros": 15, "admision_despues_del_cruce_cuadros": 15,
              "posicion_control_mediana_px": 6.0, "cuadro_salida": 15}
RULES = {
    "limitrofes": "se anotan y reportan aparte; fuera del denominador principal",
    "indeterminados": "no suman acierto ni error; se listan con motivo",
    "duplicados": "error del sistema; dos recorridos para un vehiculo humano",
    "uniones_erroneas": "error del sistema; un recorrido mezcla dos vehiculos humanos",
    "intercambio_identidad": "error del sistema; el recorrido cambia de vehiculo en el anillo",
    "motos_y_pesados": "se evaluan aparte del ensayo de ligeros",
    "reviewed_true": "solo el revisor tras reconciliar dos pasadas independientes"}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--name", required=True, help="nombre del paquete nuevo en reviews/")
    parser.add_argument("--access", required=True, help="calle de entrada, como se llama en el perfil")
    parser.add_argument("--cache", required=True, help="caché del tramo registrada en el vuelo")
    parser.add_argument("--clip-review", help="paquete que ya tiene el clip de ese tramo; sin él se recorta del video")
    parser.add_argument("--group", choices=("all", *GROUPS), default="all", help="tipo de vehículo; por defecto todos")
    parser.add_argument("--admission-frames", type=int, default=1799)
    return parser.parse_args(argv)


def _relative(path):
    try:
        return str(Path(path).relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _review_clip(source, start, frames):
    clip = package_clip(plan_manifests([source / "manifiesto.json"]))
    if clip is None or sha256_file(clip[0]) != clip[1]:
        raise ValueError(f"{source.name} no aporta un clip íntegro")
    old = json.loads((source / "recorridos.json").read_text(encoding="utf-8"))["run"]
    if (old["start_frame"], old["processed_frames"]) != (start, frames):
        raise ValueError("el clip y la caché no son del mismo tramo")
    return clip[0]


def resolve(args, root=None):
    """Insumos verificados antes de gastar la corrida."""
    folder, flight = projects.load(require_flight(args.project), root)
    if not projects.valid_name(args.name):
        raise ValueError(f"nombre de paquete inválido: {args.name!r}")
    if args.name in flight["reviews"] or (folder / "reviews" / args.name).exists():
        raise ValueError(f"el paquete {args.name} ya existe")
    for kind, name in (("cache", args.cache), ("reviews", args.clip_review)):
        if name and name not in flight[kind]:
            raise ValueError(f"{args.project} no tiene {name} en {kind}")
    profile = flight_profile(args.project, root=root)
    config = json.loads(Path(profile).read_text(encoding="utf-8")) if profile else {}
    if not marked_exits(config):
        raise ValueError("el perfil del vuelo no tiene calles marcadas: usa scripts/mark_streets.py")
    exit_destinations({"run": {"config_snapshot": config}})
    roles = config["zone_roles"].values()
    if args.access not in [role["access"] for role in roles if role["role"] == "entry"]:
        raise ValueError(f"el perfil no tiene la entrada {args.access!r}")
    cache = folder / flight["cache"][args.cache]
    signature, frames = cache_metadata(cache)
    start = signature.get("start_frame", 1)
    missing = [key for key in ("video_sha256", "model_sha256") if not signature.get(key)]
    if missing or not config.get("model_path"):
        raise ValueError(f"procedencia incompleta: {', '.join(missing) or 'model_path del perfil'}")
    if not 0 < args.admission_frames < frames:
        raise ValueError(f"la admisión debe quedar dentro de los {frames} cuadros de la caché")
    clip = _review_clip(folder / flight["reviews"][args.clip_review], start, frames) if args.clip_review else None
    return {"target": folder / "reviews" / args.name, "profile": Path(profile), "frames": frames,
            "video": flight_video(args.project, root=root), "start": start,
            "model": config["model_path"], "cache": cache, "clip": clip, "signature": signature}


def base_command(args, inputs, target):
    return [sys.executable, "main.py", "--config", str(target / "perfil.json"),
            "--video", inputs["video"], "--replay-detections", str(inputs["cache"]),
            "--start-frame", str(inputs["start"]), "--max-frames", str(inputs["frames"]),
            "--headless", "--no-save", "--journey-access", args.access,
            *([] if args.group == "all" else ["--journey-group", args.group]),
            "--journey-admission-frames", str(args.admission_frames),
            "--journey-followup-frames", str(inputs["frames"] - args.admission_frames),
            "--output-journey-observations-csv", str(target / "observaciones.csv"),
            "--output-journeys-csv", str(target / "recorridos.csv"),
            "--output-journey-events-json", str(target / "recorridos.json"),
            "--output-json", str(target / "results.json")]


def criteria(args, inputs, final):
    rules = {**RULES, "grupo_principal": args.group}
    if args.group == "all":
        rules["motos_y_pesados"] = "se cuentan junto con los ligeros; el tipo se reporta aparte"
    return {
        "schema_version": 1, "estado": "propuesto_pendiente_de_acuerdo_humano",
        "tramo": {"video": _relative(inputs["video"]),
                  "video_sha256": inputs["signature"]["video_sha256"],
                  "cuadro_inicial_fuente": inputs["start"], "cuadros_procesados": inputs["frames"],
                  "admision_relativa": [1, args.admission_frames],
                  "seguimiento_relativo": [args.admission_frames + 1, inputs["frames"]]},
        "perfil": {"archivo": _relative(final / "perfil.json"), "sha256": sha256_file(inputs["profile"]),
                   "regla": "congelado; mover las líneas exige otro paquete"},
        "modelo": {"archivo": inputs["model"], "sha256": inputs["signature"]["model_sha256"]},
        "tolerancias_propuestas": TOLERANCES, "reglas": rules,
        "acuerdo_humano": {"revisor": "", "fecha": "", "alcance": "",
                           "nota": "firmar aqui convierte las tolerancias propuestas en congeladas"}}


def _link_or_copy(source, target):
    try:
        os.link(source.resolve(), target)
    except OSError:
        shutil.copy2(source, target)


def build(args, root=None, run=subprocess.run):
    inputs = resolve(args, root)
    final = inputs["target"]
    agreement = criteria(args, inputs, final)
    work = final.with_name(f".{args.name}.en-proceso")
    work.mkdir()
    try:
        shutil.copy2(inputs["profile"], work / "perfil.json")
        run(base_command(args, inputs, work), cwd=PROJECT_ROOT, check=True)
        if inputs["clip"]:
            _link_or_copy(inputs["clip"], work / "clip.mp4")
        else:
            cut_clip(inputs["video"], inputs["start"], inputs["frames"], work / "clip.mp4", run)
        from scripts.render_annotator_map import main as render
        if render(["--package", str(work / "recorridos.json"), "--clip", str(work / "clip.mp4"),
                   "--frame", str(min(900, inputs["frames"])), "--output", str(work / "plano-lineas.png")]):
            raise ValueError("no se pudo generar el plano")
        projects.write_json(work, "criterios-congelados.json", agreement)
        pieces = {path.name: {"sha256": sha256_file(path)} for path in sorted(work.iterdir())}
        pieces["recorridos.json"]["run_id"] = json.loads(
            (work / "recorridos.json").read_text(encoding="utf-8"))["run"]["run_id"]
        projects.write_json(work, "manifiesto.json", {
            "schema_version": 1, "paquete": args.name, "creado": date.today().isoformat(),
            "acceso": args.access, "cache": {"nombre": args.cache, "sha256": sha256_file(inputs["cache"])},
            "piezas": pieces,
            "reglas": ["nada de este paquete se usa para ajustar el perfil",
                       "la referencia no copia eventos del sistema",
                       "reviewed=true solo tras reconciliacion humana"]})
        work.rename(final)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    projects.register_review(args.project, args.name, root=root)
    return final


def main(argv=None):
    args = parse_args(argv)
    try:
        print(build(args))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

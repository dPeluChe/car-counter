"""Reporte global y por recorrido de la auditoría."""

from __future__ import annotations

import csv
import json
from pathlib import Path

CASE_FIELDS = [
    "journey_number", "track_id", "access", "lane", "entry_zone", "group", "class",
    "status", "end_reason", "exit_destination", "exit_frame", "cause",
    "risk_score", "risk_reasons", "identity_decision", "candidate_track",
    "longest_gap_frames", "max_reappearance_jump_px", "review_status", "reviewed",
    "reviewer", "decision_id", "focus_kind", "focus_frame",
]


def _write_csv(path, fields, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _case_row(case):
    decision = case.get("decision") or {}
    row = {key: case.get(key, "") for key in CASE_FIELDS}
    row.update({
        "risk_reasons": ";".join(case.get("risk_reasons") or []),
        "review_status": case.get("review_status") or "pending",
        "reviewed": bool(case.get("reviewed")),
        "reviewer": case.get("reviewer") or "",
        "decision_id": decision.get("decision_id", ""),
    })
    return row


def _reconciliation_rows(reference):
    rows = []
    if not reference or not reference.get("available"):
        return rows
    for source in ("comparativa", "cortes", "huecos"):
        section = reference.get(source) or {}
        for item in section.get("differences", []):
            for difference in item.get("differences", []):
                rows.append({
                    "source": source, "auto": item.get("auto", ""),
                    "from_frame": item.get("from", ""), "to_frame": item.get("to", ""),
                    "field": difference.get("field", ""),
                    "reference": difference.get("reference", ""),
                    "actual": difference.get("actual", ""),
                    "delta": difference.get("delta", ""),
                })
    return rows


def _candidate_rows(candidate):
    rows = []
    if not candidate or not candidate.get("available"):
        return rows
    for item in candidate.get("rows", []):
        for difference in item.get("differences", []):
            rows.append({
                "journey_number": item["journey_number"],
                "field": difference.get("field", ""),
                "base": difference.get("base", ""),
                "candidate": difference.get("candidate", ""),
            })
    return rows


def _media_links(case):
    media = case.get("media") or {}
    if not media.get("available"):
        return ["Sin recortes de video para este caso."]
    lines = []
    incidents_media = media.get("incidents") or {}
    if incidents_media:
        for key, entry in incidents_media.items():
            primary = " (principal)" if key == media.get("primary_incident") else ""
            lines.append(f"Incidente `{entry.get('kind')}` cuadro {entry.get('frame')}{primary}:")
            for label in ("antes", "durante", "despues"):
                crop = (entry.get("crops") or {}).get(label)
                if crop:
                    note = "" if crop.get("observed", True) else " — sin observación exacta"
                    lines.append(f"- {label}: [limpio]({Path(crop['clean']).name}) "
                                 f"[marcado]({Path(crop['marked']).name}){note}")
    else:
        for label in ("antes", "durante", "despues"):
            entry = (media.get("crops") or {}).get(label)
            if entry:
                lines.append(f"- {label}: [limpio]({Path(entry['clean']).name}) "
                             f"[marcado]({Path(entry['marked']).name})")
    clips = media.get("clips") or {}
    if clips:
        span = media.get("clip_span") or {}
        span_text = ""
        if span:
            span_text = (f" — cuadros {span.get('start')} a {span.get('end')}, "
                         f"foco {span.get('focus')}")
        lines.append("- Clips" + span_text + ": " + ", ".join(
            f"[{label}]({Path(path).name})" for label, path in sorted(clips.items())))
    return lines


def _case_markdown(case, reference, candidate):
    lines = [
        f"# Recorrido {case['journey_number']}", "",
        f"ID {case['track_id']} · {case['class']} ({case['group']}) · acceso {case['access']} · "
        f"carril {case['lane'] or 'sin declarar'} · estado `{case['status']}` · causa `{case['cause']}`", "",
        f"Riesgo {case['risk_score']}: {', '.join(case.get('risk_reasons') or [])}.", "",
        "## Momentos", "",
        "| Momento | Cuadro relativo | Cuadro original | x | y |", "|---|---:|---:|---:|---:|",
    ]
    for label in ("antes", "durante", "despues"):
        moment = case.get("moments", {}).get(label) or {}
        lines.append(f"| {label} | {moment.get('relative_frame', '')} | "
                     f"{moment.get('source_frame', '')} | {moment.get('x', '')} | {moment.get('y', '')} |")
    lines += ["", f"Foco `{case['focus_kind']}` en cuadro {case['focus_frame']} "
                  f"(original {case['moments'].get('durante', {}).get('source_frame', '')}).", ""]
    incidents = case.get("incidents") or []
    if len(incidents) > 1:
        lines += ["## Incidentes", "",
                  "| Tipo | Cuadro | Detalle |", "|---|---:|---|"]
        for incident in incidents:
            detail = ""
            if incident["kind"] == "corte" and incident.get("candidate_first_frame") is not None:
                detail = (f"candidato {incident.get('candidate_track')} inicia en "
                          f"{incident['candidate_first_frame']}")
            elif incident["kind"] == "hueco" and incident.get("gap"):
                detail = (f"hueco de {incident['gap']['frames']} cuadros "
                          f"({incident['gap']['from_frame']} a {incident['gap']['to_frame']})")
            lines.append(f"| {incident['kind']} | {incident['frame']} | {detail} |")
        lines.append("")
    lines += _media_links(case) + [""]
    gap = case.get("longest_gap")
    if gap:
        lines += ["## Hueco más largo", "",
                  f"Cuadros {gap['from_frame']} a {gap['to_frame']}, {gap['frames']} cuadros ausentes. "
                  f"Huecos totales: {case['gap_count']}.", ""]
    else:
        lines += ["## Hueco más largo", "", "Sin huecos internos.", ""]
    identity = case.get("identity")
    lines += ["## Identidad y candidatos", ""]
    if identity:
        evidence = identity.get("evidence") or {}
        lines += [
            f"Decisión automática `{identity.get('decision')}`, causa `{identity.get('cause')}`, "
            f"motivo `{identity.get('reason')}`, candidato {identity.get('candidate_track')}.", "",
            f"Error de proyección {evidence.get('projection_error_px', '')} px, "
            f"dirección {evidence.get('direction_degrees', '')} grados, "
            f"tamaño {evidence.get('size_ratio', '')}, avisos {identity.get('warnings') or []}.", "",
        ]
        alternatives = identity.get("alternatives") or []
        if alternatives:
            lines.append("Alternativas: " + ", ".join(
                f"{item['track_id']}({','.join(item.get('reasons') or []) or 'ok'})"
                for item in alternatives))
            lines.append("")
    else:
        lines += ["Sin asociación automática en el reporte de identidad.", ""]
    candidate_result = case.get("candidate_result")
    if candidate_result:
        lines += ["## Resultado candidato", "",
                  f"Estado `{candidate_result.get('status')}`, destino "
                  f"{candidate_result.get('exit_destination') or 'sin salida'}, "
                  f"cuadro {candidate_result.get('exit_frame') or ''}, "
                  f"fragmentos recuperados {candidate_result.get('recovered_track_ids') or []}.", ""]
    decision = case.get("decision")
    lines += ["## Decisión humana", ""]
    if decision:
        lines += [f"Decisión `{decision.get('decision')}` del revisor {decision.get('reviewer')} "
                  f"({decision.get('reviewed_at')}): {decision.get('motive')}. "
                  f"ID {decision.get('decision_id')}, reviewed={decision.get('reviewed')}.", ""]
    else:
        lines += ["Pendiente de revisión humana. `reviewed=false`.", ""]
    lines += ["## Reconciliación", ""]
    if reference and reference.get("available"):
        for source in ("comparativa", "cortes", "huecos"):
            section = reference.get(source) or {}
            for item in section.get("differences", []):
                if int(item.get("auto", -1)) != int(case["journey_number"]):
                    continue
                fields = ", ".join(f"{diff['field']}: {diff['reference']} -> {diff['actual']}"
                                   for diff in item.get("differences", []))
                lines.append(f"- {source}: {fields}")
        if not lines[-1].startswith("- "):
            lines.append("Sin diferencias contra las referencias disponibles.")
    else:
        lines.append("Sin referencias externas para contrastar.")
    if candidate and candidate.get("available"):
        for item in candidate.get("rows", []):
            if int(item["journey_number"]) != int(case["journey_number"]):
                continue
            lines.append("- Candidato: " + ", ".join(
                f"{diff['field']}: {diff['base']} -> {diff['candidate']}"
                for diff in item["differences"]))
    lines += ["", "Solo el revisor humano puede marcar `reviewed=true`; este reporte no modifica la corrida original."]
    return "\n".join(lines) + "\n"


def _global_markdown(payload):
    summary = payload["summary"]
    panel = payload.get("panel") or {}
    lines = [
        "# Auditoría de recorridos", "",
        f"Corrida `{payload['run_version'].get('run_id', '')}`, "
        f"{summary['cases_total']} recorridos, {summary['cases_filtered']} mostrados con los filtros activos.", "",
        f"Riesgo: alto {summary['risk']['alto']}, medio {summary['risk']['medio']}, "
        f"sin alertas {summary['risk']['sin_alertas']}. Revisados por humano: "
        f"{summary['reviewed_true']} de {summary['cases_filtered']}.", "",
        "## Panel, eventos y OD", "",
        f"Panel: {panel.get('panel', {})}. Consistente: {panel.get('consistent')}.", "",
    ]
    if panel.get("issues"):
        lines += [f"- {issue}" for issue in panel["issues"]] + [""]
    reference = payload.get("reference") or {}
    if reference.get("available"):
        lines += ["## Contraste con referencias", ""]
        for source in ("comparativa", "cortes", "huecos"):
            section = reference.get(source)
            if not section:
                continue
            lines.append(f"- {source}: {section.get('rows', '')} filas, "
                         f"{section.get('matched', '')} emparejadas, "
                         f"{section.get('difference_count', 0)} con diferencias.")
        lines.append("")
    candidate = payload.get("candidate_differences") or {}
    if candidate.get("available"):
        lines += ["## Diferencias base/candidato", "",
                  f"Eventos base {candidate.get('base_events')} y candidato "
                  f"{candidate.get('candidate_events')}; {candidate.get('changed')} recorridos cambiaron.", ""]
    lines += ["## Recorridos", "",
              "| N | ID | Estado | Destino | Causa | Riesgo | Revisión | Reporte |", "|---:|---:|---|---|---|---:|---|---|"]
    for case in payload["cases"]:
        lines.append(
            f"| {case['journey_number']} | {case['track_id']} | {case['status']} | "
            f"{case['exit_destination'] or ''} | {case['cause']} | {case['risk_score']} | "
            f"{case.get('review_status')} | [casos/{case['journey_number']}/reporte.md]"
            f"(casos/{case['journey_number']}/reporte.md) |")
    lines += ["", "Los reportes por recorrido incluyen recortes limpios y marcados, hueco más largo, "
                  "asociaciones, decisión humana y diferencias de reconciliación.", "",
              "La referencia ciega de TODO-028 y los archivos de la corrida original no se modifican."]
    return "\n".join(lines) + "\n"


REPORT_FILES = ("report.json", "report.md", "casos.csv", "reconciliacion.csv",
                "diferencias-candidato.csv")


def write_outputs(output_dir, payload, cases):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "report.md").write_text(_global_markdown(payload), encoding="utf-8")
    _write_csv(output / "casos.csv", CASE_FIELDS, [_case_row(case) for case in cases])
    reconciliation = _reconciliation_rows(payload.get("reference"))
    if reconciliation:
        _write_csv(output / "reconciliacion.csv",
                   ["source", "auto", "from_frame", "to_frame", "field", "reference", "actual", "delta"],
                   reconciliation)
    candidate = _candidate_rows(payload.get("candidate_differences"))
    if candidate:
        _write_csv(output / "diferencias-candidato.csv",
                   ["journey_number", "field", "base", "candidate"], candidate)
    for case in cases:
        case_dir = output / "casos" / str(case["journey_number"])
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "reporte.json").write_text(
            json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (case_dir / "reporte.md").write_text(
            _case_markdown(case, payload.get("reference"), payload.get("candidate_differences")),
            encoding="utf-8")
    return output / "report.md"

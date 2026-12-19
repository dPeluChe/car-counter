"""Contraste con referencias de la regresión, panel, eventos y matriz OD."""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from carcounter.journey_reference_match import match_reference_cases


def _read_csv(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def _find_reference(directory, preferred, pattern):
    path = Path(directory) / preferred
    if path.exists():
        return path
    matches = sorted(Path(directory).glob(pattern))
    return matches[0] if matches else None


def _int(value):
    return int(float(value)) if value not in (None, "") else None


def _float(value):
    return float(value) if value not in (None, "") else None


def _diff(field, reference, actual, *, tolerance=0.0):
    if isinstance(reference, (int, float)) and isinstance(actual, (int, float)):
        delta = round(float(actual) - float(reference), 3)
        if abs(delta) <= tolerance:
            return None
    elif (reference in (None, "") and actual in (None, "")) or reference == actual:
        return None
    else:
        delta = None
    return {"field": field, "reference": reference, "actual": actual, "delta": delta}


def _compare_row(case, pairs, tolerance_fields=None):
    differences = []
    tolerance_fields = tolerance_fields or {}
    for field, reference, actual in pairs:
        difference = _diff(field, reference, actual,
                           tolerance=tolerance_fields.get(field, 0.0))
        if difference:
            differences.append(difference)
    return differences


def _resolver(mapping, by_number, method):
    def resolve(number):
        if number in mapping:
            case_number = mapping[number]["case_number"]
            return by_number.get(case_number), case_number, method
        if method in ("entrada", "track_id"):
            return None, None, "sin_pareja"
        case = by_number.get(number)
        if case is not None:
            return case, number, "numero_incierto"
        return None, None, "sin_pareja"
    return resolve


def _gap_key(row):
    return (_int(row.get("desde")), _int(row.get("hasta")), _int(row.get("hueco")))


def _reconcile_huecos(path, by_number_reference, resolve):
    rows = _read_csv(path)
    matched = missing = extra = flow_compared = flow_missing = 0
    differences = []
    total_pairs = 0
    for number, reference_rows in sorted(by_number_reference.items()):
        case, case_number, method = resolve(number)
        reference_keys = {_gap_key(row) for row in reference_rows}
        flow_reference = {_gap_key(row): _float(row.get("error_px")) for row in reference_rows}
        our_gaps = {}
        recovery_flow = {}
        if case is not None:
            our_gaps = {(gap["from_frame"], gap["to_frame"], gap["frames"]): gap
                        for gap in case.get("gaps", [])}
            for incident in case.get("recovery_gaps") or []:
                key = (incident.get("from_frame"), incident.get("to_frame"))
                flow = (incident.get("flow") or {}).get("error_px")
                if key[0] is not None and flow is not None:
                    recovery_flow[key] = flow
        union = sorted(reference_keys | set(our_gaps), key=lambda key: (key[0] or 0, key[1] or 0))
        total_pairs += len(union)
        for key in union:
            in_reference = key in reference_keys
            in_ours = key in our_gaps
            label = {"auto": number, "recorrido": case_number, "from": key[0], "to": key[1]}
            if in_reference and in_ours:
                matched += 1
                reference_error = flow_reference.get(key)
                flow = recovery_flow.get((key[0], key[1]))
                if reference_error is not None and flow is not None:
                    flow_compared += 1
                    diff = _diff("error_flujo_px", reference_error, flow, tolerance=0.5)
                    if diff:
                        differences.append({**label, "differences": [diff]})
                else:
                    flow_missing += 1
                    differences.append({**label, "differences": [{
                        "field": "error_flujo_px", "reference": reference_error,
                        "actual": flow, "delta": None, "note": "dato_ausente"}]})
            elif in_reference:
                missing += 1
                differences.append({**label, "differences": [{
                    "field": "hueco", "reference": key[2], "actual": None, "delta": None}]})
            else:
                extra += 1
                differences.append({**label, "differences": [{
                    "field": "hueco", "reference": None, "actual": key[2], "delta": None}]})
    return {
        "rows": len(rows), "pairs": total_pairs, "matched": matched, "missing": missing,
        "extra": extra, "differences": differences, "difference_count": len(differences),
        "flow_compared": flow_compared, "flow_missing_data": flow_missing,
        "temporal_coverage": round(matched / total_pairs, 3) if total_pairs else None,
        "numeric_coverage": round(flow_compared / matched, 3) if matched else None,
    }


def reconcile_reference(cases, reference_dir, *, rows=None, tolerance=0.05):
    """Contrasta casos con comparativa, cortes y huecos de la regresión fija.

    El cruce se hace por identidad de entrada cuando hay correspondencias y
    posiciones; por ID compartido con las mismas observaciones; el número de
    admisión solo queda como fallback incierto y rotulado.
    """
    directory = Path(reference_dir) if reference_dir else None
    if directory is None or not directory.is_dir():
        return {"available": False}
    by_number = {int(case["journey_number"]): case for case in cases}
    result = {"available": True, "directory": str(directory)}
    matching = match_reference_cases(reference_dir, cases, rows or [])
    result["matching"] = matching
    resolve = _resolver(matching.get("mapping") or {}, by_number, matching.get("method"))
    id_verified = matching.get("method") == "track_id"

    comparativa = _find_reference(directory, "comparativa-42.csv", "comparativa*.csv")
    if comparativa:
        rows_ref = _read_csv(comparativa)
        differences, missing, matched = [], [], 0
        for row in rows_ref:
            number = _int(row.get("auto"))
            case, case_number, method = resolve(number)
            if case is None:
                missing.append({"auto": number, "method": method})
                continue
            matched += 1
            state = "Salida" if case["status"] == "exit_counted" else "Sin salida"
            pairs = [
                ("estado", row.get("estado") or "", state),
                ("destino", row.get("destino") or "", case["exit_destination"]),
                ("cuadro_salida", _int(row.get("cuadro_salida")), case["exit_frame"]),
                ("cuadro_fin", _int(row.get("cuadro_fin")), case["last_observation_frame"]),
                ("observaciones", _int(row.get("observaciones")), case["observations"]),
                ("mayor_hueco", _int(row.get("mayor_hueco")), case["longest_gap_frames"]),
                ("max_paso_px", _float(row.get("max_paso_px")), case.get("max_step_px")),
                ("mayor_salto_px", _float(row.get("mayor_salto_px")), case.get("max_jump_px")),
            ]
            if id_verified or method == "numero_incierto":
                pairs.insert(0, ("id_motor", _int(row.get("id_motor")), case["track_id"]))
            diffs = _compare_row(case, pairs, tolerance_fields={
                "mayor_salto_px": tolerance, "max_paso_px": tolerance})
            if diffs:
                differences.append({"auto": number, "recorrido": case_number,
                                    "method": method, "differences": diffs})
        result["comparativa"] = {
            "file": str(comparativa), "rows": len(rows_ref), "matched": matched,
            "missing": missing, "differences": differences,
            "difference_count": len(differences), "id_motor_verified": bool(id_verified),
        }

    cortes = _find_reference(directory, "cortes.csv", "cortes*.csv")
    if cortes:
        rows_ref = _read_csv(cortes)
        differences, missing, matched = [], [], 0
        for row in rows_ref:
            number = _int(row.get("auto"))
            case, case_number, method = resolve(number)
            if case is None:
                missing.append({"auto": number, "method": method})
                continue
            matched += 1
            evidence = (case.get("identity") or {}).get("evidence") or {}
            candidate = case.get("candidate") or {}
            pairs = [
                ("fin", _int(row.get("fin")), case["last_observation_frame"]),
                ("id_posible", _int(row.get("id_posible")), case["candidate_track"]),
                ("inicio_posible", _int(row.get("inicio_posible")), candidate.get("first_frame")),
                ("diferencia_cuadros", _int(row.get("diferencia_cuadros")),
                 (candidate.get("first_frame") - case["last_observation_frame"])
                 if candidate.get("first_frame") is not None else None),
                ("error_proyeccion_px", _float(row.get("error_proyeccion_px")),
                 evidence.get("projection_error_px")),
            ]
            if id_verified or method == "numero_incierto":
                pairs.insert(0, ("id_motor", _int(row.get("id_motor")), case["track_id"]))
            candidate_result = case.get("candidate_result") or {}
            if candidate_result.get("exit_frame") not in (None, "") and row.get("cuadro_zona"):
                pairs.append(("cuadro_zona", _int(row.get("cuadro_zona")),
                              _int(candidate_result.get("exit_frame"))))
            diffs = _compare_row(case, pairs, tolerance_fields={"error_proyeccion_px": 0.05})
            if diffs:
                differences.append({"auto": number, "recorrido": case_number,
                                    "method": method, "differences": diffs})
        result["cortes"] = {
            "file": str(cortes), "rows": len(rows_ref), "matched": matched,
            "missing": missing, "differences": differences,
            "difference_count": len(differences),
        }

    huecos = _find_reference(directory, "huecos-42.csv", "huecos*.csv")
    if huecos:
        by_number_reference = defaultdict(list)
        for row in _read_csv(huecos):
            by_number_reference[_int(row.get("auto"))].append(row)
        section = _reconcile_huecos(huecos, by_number_reference, resolve)
        section["file"] = str(huecos)
        result["huecos"] = section
    return result


def candidate_differences(base_package, candidate_package):
    """Diferencias por recorrido entre resultados base y candidato."""
    if not candidate_package:
        return {"available": False}
    base = {int(row["journey_number"]): row for row in base_package.get("journeys", [])}
    candidate = {int(row["journey_number"]): row for row in candidate_package.get("journeys", [])}
    rows = []
    for number in sorted(set(base) | set(candidate)):
        before, after = base.get(number), candidate.get(number)
        if before is None or after is None:
            rows.append({"journey_number": number, "differences": [
                {"field": "existencia", "base": before is not None, "candidate": after is not None}]})
            continue
        differences = []
        for field in ("status", "end_reason", "exit_destination", "exit_frame",
                      "last_observation_frame", "event_count"):
            if before.get(field) != after.get(field):
                differences.append({"field": field, "base": before.get(field),
                                    "candidate": after.get(field)})
        if differences:
            rows.append({"journey_number": number, "differences": differences})
    return {
        "available": True, "changed": len(rows),
        "base_events": len(base_package.get("events", [])),
        "candidate_events": len(candidate_package.get("events", [])),
        "rows": rows,
    }


def reconcile_panel(package, results_path=None, *, strict=False):
    """Reconcilia panel de recorridos, eventos y matriz origen/destino.

    `consistent` exige consistencia interna y, cuando hay results.json, externa:
    destino, origen y cuadro por recorrido, sin huérfanos ni totales incompletos.
    """
    journeys = package.get("journeys", [])
    events = package.get("events", [])
    events_by_journey = Counter(int(event["journey_number"]) for event in events)
    journey_numbers = {int(row["journey_number"]) for row in journeys}
    status_counts = Counter(row.get("status") for row in journeys)
    od = defaultdict(lambda: defaultdict(int))
    for event in events:
        od[event.get("origin") or ""][event.get("destination") or ""] += 1
    issues = []
    totals = package.get("totals") or {}
    if totals and totals.get("events") not in (None, "") and int(totals["events"]) != len(events):
        issues.append(f"totals.events={totals['events']} vs events={len(events)}")
    if totals and totals.get("exit_counted") not in (None, ""):
        if int(totals["exit_counted"]) != status_counts.get("exit_counted", 0):
            issues.append("totals.exit_counted no coincide con journeys")
    if totals and totals.get("journeys") not in (None, "") and int(totals["journeys"]) != len(journeys):
        issues.append(f"totals.journeys={totals['journeys']} vs journeys={len(journeys)}")
    for event in events:
        if int(event.get("journey_number", -1)) not in journey_numbers:
            issues.append(f"evento huérfano sin recorrido: {event.get('journey_number')}")
            break
    for journey in journeys:
        number = int(journey["journey_number"])
        count = events_by_journey.get(number, 0)
        if journey.get("status") == "exit_counted" and count != 1:
            issues.append(f"recorrido {number}: exit_counted con {count} eventos")
        if journey.get("status") != "exit_counted" and count:
            issues.append(f"recorrido {number}: sin salida con {count} eventos")
    result = {
        "panel": {
            "journeys": len(journeys), "status_counts": dict(status_counts),
            "events": len(events), "multiple_event_journeys": sorted(
                number for number, count in events_by_journey.items() if count > 1),
        },
        "od_matrix": {origin: dict(destinations) for origin, destinations in sorted(od.items())},
        "issues": issues,
        "internal_consistent": not issues,
    }
    external_consistent = None
    if results_path:
        results = json.loads(Path(results_path).read_text(encoding="utf-8"))
        tracks = {int(row["track_id"]): int(row["journey_number"]) for row in journeys}
        all_events = results.get("counting_events", [])
        filtered = [event for event in all_events if int(event.get("track_id", -1)) in tracks]
        by_number = defaultdict(list)
        for event in filtered:
            by_number[tracks[int(event["track_id"])]].append(event)
        package_by_number = defaultdict(list)
        for event in events:
            package_by_number[int(event["journey_number"])].append(event)
        differences = []
        for number in sorted(set(by_number) | set(package_by_number)):
            expected = sorted((event.get("frame"), event.get("origin"), event.get("destination"))
                              for event in by_number.get(number, []))
            actual = sorted((event.get("frame"), event.get("origin"), event.get("destination"))
                            for event in package_by_number.get(number, []))
            if expected != actual:
                differences.append({"journey_number": number, "results": expected, "package": actual})
        od_results = defaultdict(lambda: defaultdict(int))
        for event in filtered:
            od_results[event.get("origin") or ""][event.get("destination") or ""] += 1
        od_equal = dict(
            (origin, dict(destinations)) for origin, destinations in sorted(od_results.items())
        ) == result["od_matrix"]
        external_consistent = not differences and od_equal
        result["results_comparison"] = {
            "file": str(results_path), "filtered_events": len(filtered),
            "total_results_events": len(all_events),
            "differences": differences, "difference_count": len(differences),
            "od_equal": od_equal,
        }
    result["external_consistent"] = external_consistent
    result["consistent"] = result["internal_consistent"] and external_consistent is not False
    if strict and not result["consistent"]:
        raise ValueError(
            f"panel inconsistente: {len(issues)} incidencias internas, "
            f"consistencia externa {external_consistent}")
    return result

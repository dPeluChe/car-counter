"""Resumen y markdown de la evaluación independiente."""

from __future__ import annotations

ANOMALY_LABELS = {"duplicates": "duplicados", "unions": "uniones",
                  "tie_deficit": "déficit por empate", "system_only": "recorridos sin referencia"}


def summary_rows(evaluations):
    rows = []
    for name, evaluation in evaluations.items():
        counts = evaluation["counts"]
        coverage = evaluation["coverage"]
        main, total = evaluation["indicators"]["main"], evaluation["indicators"]["total"]
        rows.append({
            "variant": name,
            "matched": counts.get("emparejado", 0),
            "omitted": counts.get("omitido", 0),
            "not_evaluable": counts.get("no_evaluable", 0),
            "wrong_vehicle": counts.get("vehiculo_distinto", 0),
            "destination_correct": counts.get("destino_correcto", 0),
            "destination_offset": counts.get("destino_correcto_desfasado", 0),
            "destination_wrong": counts.get("destino_destino_incorrecto", 0),
            "exit_missing": counts.get("destino_salida_ausente", 0),
            "exit_spurious": counts.get("destino_salida_espuria", 0),
            "duplicates": main["duplicates"],
            "unions": main["unions"],
            "system_only": main["system_only"],
            "tie_deficit": main["tie_deficit"],
            "mixed_groups": evaluation["indicators"]["mixed"],
            "all_groups": total,
            "system_borderline": len(evaluation.get("system_borderline_journeys", [])),
            "human_vehicles": coverage["human_vehicles"],
            "in_main": coverage["in_main_evaluation"],
        })
    return rows


def markdown_lines(level, summary, evaluations, identical_variant):
    lines = ["# Evaluación del minuto reservado", ""]
    lines.append(f"**Resultado {level['nivel']}**" + (
        " — " + "; ".join(level["razones"]) if level["razones"] else
        ": criterios firmados y referencia reconciliada verificada."))
    lines.append("")
    lines.append("| variante | emparejados | omitidos | no evaluable | destino correcto | destino incorrecto | espurias | duplicados | uniones | déficit por empate | sin referencia |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in summary:
        lines.append(
            f"| {row['variant']} | {row['matched']} | {row['omitted']} | {row['not_evaluable']} "
            f"| {row['destination_correct']} | {row['destination_wrong']} | {row['exit_spurious']} "
            f"| {row['duplicates']} | {row['unions']} | {row['tie_deficit']} "
            f"| {row['system_only']} |")
    for row in summary:
        mixed = {name: count for name, count in row["mixed_groups"].items() if count}
        extra = {name: count - row[name] - mixed.get(name, 0)
                 for name, count in row["all_groups"].items()
                 if count != row[name] + mixed.get(name, 0)}
        for label, counts in (("Fuera del grupo principal", extra),
                              ("Sin grupo atribuible por empate", mixed)):
            if counts:
                lines.append("")
                lines.append(f"{label} ({row['variant']}): " + ", ".join(
                    f"{ANOMALY_LABELS[name]} {count}" for name, count in counts.items()) + ".")
    if identical_variant:
        lines.append("")
        lines.append(f"Variante recuperación: {identical_variant['status']} — {identical_variant['reason']}.")
    lag = evaluations["base"].get("entry_lag_frames") or []
    if lag:
        median = lag[len(lag) // 2] if len(lag) % 2 else (lag[len(lag) // 2 - 1] + lag[len(lag) // 2]) / 2
        lines.append("")
        lines.append(f"Desfase de admisión contra cruce físico humano (base): mediana {median} cuadros, "
                     f"mínimo {lag[0]}, máximo {lag[-1]}, {len(lag)} vehículos. "
                     "Negativo: la admisión precede al cruce, como se esperaba.")
    lines.append("")
    lines.append("## Aforo por ruta (humano contra sistema, variante base)")
    lines.append("")
    base_routes = evaluations["base"]["routes"]
    all_routes = sorted(set(base_routes["human"]) | set(base_routes["system"]))
    lines.append("| ruta | humano | sistema |")
    lines.append("|---|---:|---:|")
    for route in all_routes:
        lines.append(f"| {route} | {base_routes['human'].get(route, 0)} | {base_routes['system'].get(route, 0)} |")
    borderline = evaluations["base"].get("system_borderline_journeys") or []
    spurious = evaluations["base"]["system_only_journeys"]
    total = evaluations["base"]["indicators"]["total"]["system_only"]
    lines.append("")
    lines.append(f"Recorridos del sistema sin referencia en la variante base, todos los grupos: {total}; "
                 f"{len(spurious)} firmes ({spurious}) y {total - len(spurious)} de empates sin decidir. "
                 f"Aparte, {len(borderline)} limítrofes de inicio ({borderline}).")
    contested = evaluations["base"].get("system_contested_journeys") or []
    if contested:
        lines.append(f"Recorridos en disputa por empate, sin vehículo firme: {contested}.")
    residuals = base_routes.get("residuals") or {}
    residual_bits = []
    if residuals.get("system_other_groups"):
        residual_bits.append(f"otros grupos del sistema {residuals['system_other_groups']}")
    if residuals.get("system_ungrouped"):
        residual_bits.append(f"{residuals['system_ungrouped']} recorridos del sistema sin grupo")
    if residuals.get("human_other_groups"):
        residual_bits.append(f"otros grupos humanos {residuals['human_other_groups']}")
    if residuals.get("human_ungrouped"):
        residual_bits.append(f"{residuals['human_ungrouped']} vehículos humanos sin grupo")
    reconciliation = evaluations["base"].get("reconciliation") or {}
    if residual_bits:
        lines.append("Fuera del grupo principal: " + "; ".join(residual_bits) + ".")
    lines.append(f"Reconciliación de la matriz dentro del grupo principal: "
                 f"{'consistente' if reconciliation.get('consistent') else 'INCONSISTENTE'} "
                 f"(recorridos {reconciliation.get('journeys')}, en grupo {reconciliation.get('in_main_group')}, "
                 f"filas de matriz {reconciliation.get('matrix_rows_total')}).")
    lines.append("")
    lines.append("Los limítrofes e indeterminados se reportan aparte en `evaluacion.json`; "
                 "los vehículos sin puntos de control no permiten descartar uniones.")
    return lines

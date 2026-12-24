#!/usr/bin/env python3
"""Comprueba si el modelo de semáforos reproduce el video y, solo entonces, prueba otros tiempos de verde."""
import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter import projects, signal_plans, signal_study

CASES, TRAINING, CHANGES = 24, 3, (-8, -4, 4, 8)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--run", required=True, help="carpeta de runs/ con el tramo analizado")
    parser.add_argument("--rounds", type=int, default=150, help="propuestas que prueba la búsqueda")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--check-only", action="store_true", help="solo comprobar, sin probar cambios")
    return parser.parse_args(argv)


def show_check(verdict, order):
    print("\nPor línea, en los ciclos que el modelo no vio (contado / modelo, GEH):")
    for kind, name in (("O", "entradas"), ("R", "anillo"), ("D", "salidas")):
        cells = [f"{kind}{s} {verdict['lines'][kind + s][0]}/{verdict['lines'][kind + s][1]:.0f} ({verdict['geh'][kind + s]:.1f})" for s in order]
        print(f"  {name:9}" + "  ".join(cells))
    print("  autos a la vista antes de la línea " + "  ".join(f"O{s} {real:.0f}/{model:.0f}" for s, (real, model) in verdict["queues"].items()))
    print(f"  dentro de la glorieta {verdict['ring'][0]:.0f}/{verdict['ring'][1]:.0f}")
    checks = verdict["checks"]
    print(f"  líneas con GEH menor de 5: {checks['flows']:.0%} · calles con autos a la vista parecidos: {checks['queues']:.0%} · "
          f"diferencia en el anillo: {checks['ring']:.0%}")
    print("  RESULTADO: " + ("reproduce el video" if verdict["accepted"] else "NO reproduce el video; no se prueban cambios"))


def on_each(job):
    return signal_plans.on_each(*job)


def try_plans(part, site, model, rounds, workers):
    order = site["order"]
    base = signal_plans.current_plan(part, order, model["edges"])
    needs = signal_plans.demand(part, base["cycle"])
    versions = signal_plans.plausible(part, site, model, needs, CASES + TRAINING)
    cases, training = versions[TRAINING:], [(model, needs), *versions[:TRAINING]]
    names, plans = zip(*((f"O{s} {extra:+d} s", plan) for s in order for extra in CHANGES
                         if signal_plans.valid(plan := signal_plans.changed(base, s, extra))))
    with ProcessPoolExecutor(workers) as pool:
        searches = [pool.submit(signal_plans.improve, base, training, [seed], rounds, seed) for seed in range(workers)]
        before, *singles = pool.map(on_each, [(plan, cases) for plan in (base, *plans)])
        best = min((search.result() for search in searches), key=lambda found: found[1])[0]
    return base, [(name, plan, signal_plans.effect(before, after)) for name, plan, after in zip(names, plans, singles)], \
        ("mejor reparto", best, signal_plans.effect(before, signal_plans.on_each(best, cases)))


def show_plans(base, singles, best, order):
    print(f"\nCiclo {base['cycle']:.0f} s. Verdes actuales: " + ", ".join(f"O{s} {base['entries'][s][1]:.0f} s" for s in order))
    print("Cambio SIMULADO del tiempo por auto (rango de 8 de cada 10 casos; negativo es mejor):")
    for name, plan, result in [*sorted(singles, key=lambda item: item[2]["percent"][1])[:6], best]:
        low, middle, high = result["percent"]
        print(f"  {name:14} {middle:+5.1f} %  de {low:+.1f} a {high:+.1f}  mejora en {result['better']:.0%} de los casos")
    print("  Verdes del mejor reparto: " + ", ".join(f"O{s} {best[1]['entries'][s][1]:.0f} s" for s in order))


def main(argv=None):
    args = parse_args(argv)
    try:
        part, site, folder = signal_study.load_part(args.project, args.run)
        verdict, model = signal_study.check(part, site), signal_study.calibrate([part], site)
        show_check(verdict, site["order"])
        record = {"version": 1, "simulated": True, "check": verdict, "model": model}
        if verdict["accepted"] and not args.check_only:
            base, singles, best = try_plans(part, site, model, args.rounds, args.workers)
            show_plans(base, singles, best, site["order"])
            record.update(base=base, best={"plan": best[1], **best[2]},
                          singles=[{"name": name, "plan": plan, **result} for name, plan, result in singles])
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    target = folder / "simulacion"
    target.mkdir(exist_ok=True)
    projects.write_json(target, "resultado.json", record, indent=1, default=float)
    print(f"\n{target / 'resultado.json'}")
    return 0 if verdict["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

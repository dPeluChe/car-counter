"""Decisiones humanas de auditoría, guardadas aparte de la corrida original."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

ALLOWED_DECISIONS = {"confirmed", "rejected", "needs_review", "identity_corrected"}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _canonical(value):
    return json.dumps(value or {}, ensure_ascii=False, sort_keys=True, default=str)


def new_store(run_id, run_version=None):
    return {
        "schema_version": 1,
        "run_id": str(run_id or ""),
        "run_version": dict(run_version or {}),
        "decisions": [],
        "history": [],
    }


def load_store(path, run_id=None, run_version=None):
    path = Path(path)
    if not path.exists():
        return new_store(run_id, run_version)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("decisions"), list):
        raise ValueError(f"{path}: almacén de decisiones inválido")
    data.setdefault("schema_version", 1)
    data.setdefault("run_id", "")
    data.setdefault("run_version", {})
    data.setdefault("history", [])
    if run_id and data["run_id"] and str(run_id) != data["run_id"]:
        raise ValueError(
            f"{path}: las decisiones pertenecen a la corrida {data['run_id']}, no a {run_id}")
    if run_version and data["run_version"] and _canonical(run_version) != _canonical(data["run_version"]):
        raise ValueError(f"{path}: la versión de corrida no coincide con las decisiones guardadas")
    if not data["run_id"] and run_id:
        data["run_id"] = str(run_id)
    if not data["run_version"] and run_version:
        data["run_version"] = dict(run_version)
    return data


def save_store(path, store):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _active_for(store, journey_number):
    for decision in reversed(store["decisions"]):
        if int(decision["journey_number"]) == int(journey_number) and decision.get("active"):
            return decision
    return None


def record_decision(path, *, run_id, run_version, journey_number, reviewer, motive,
                    decision="confirmed", reviewed=False, candidate_track=None, reviewed_at=None,
                    candidate_relation=None):
    """Registra una decisión humana; reviewed=true solo si el llamador lo declara explícitamente."""
    reviewer = str(reviewer or "").strip()
    motive = str(motive or "").strip()
    if not reviewer:
        raise ValueError("La decisión requiere revisor humano")
    if not motive:
        raise ValueError("La decisión requiere motivo")
    if decision not in ALLOWED_DECISIONS:
        raise ValueError(f"Decisión desconocida: {decision}")
    if not isinstance(reviewed, bool):
        raise ValueError("reviewed debe ser booleano")
    store = load_store(path, run_id=run_id, run_version=run_version)
    previous = _active_for(store, journey_number)
    existing = {row["decision_id"] for row in store["decisions"]}
    index = len(store["decisions"]) + 1
    decision_id = f"d{index:04d}"
    while decision_id in existing:
        index += 1
        decision_id = f"d{index:04d}"
    timestamp = reviewed_at or _now()
    if previous is not None:
        previous["active"] = False
        previous["superseded_by"] = decision_id
    if candidate_relation not in (None, "incidente", "propuesta_humana"):
        raise ValueError(f"relación de candidato desconocida: {candidate_relation}")
    if candidate_relation == "propuesta_humana" and len(motive) < 20:
        raise ValueError(
            "una propuesta humana nueva exige la evidencia en el motivo (al menos 20 caracteres)")
    entry = {
        "decision_id": decision_id, "journey_number": int(journey_number),
        "decision": decision, "candidate_track": candidate_track,
        "candidate_relation": candidate_relation,
        "reviewer": reviewer, "reviewed_at": timestamp, "motive": motive,
        "run_id": str(run_id), "run_version": dict(run_version or {}),
        "reviewed": bool(reviewed), "active": True,
        "supersedes": previous["decision_id"] if previous else None,
        "superseded_by": None, "undone": False,
    }
    store["decisions"].append(entry)
    store["history"].append({
        "action": "record", "decision_id": decision_id, "journey_number": int(journey_number),
        "reviewer": reviewer, "at": timestamp, "supersedes": entry["supersedes"],
    })
    save_store(path, store)
    return entry


def undo_decision(path, decision_id, *, reviewer="", undone_at=None, run_id=None, run_version=None):
    """Deshace una decisión activa y reactiva la anterior si existía."""
    reviewer = str(reviewer or "").strip()
    if not reviewer:
        raise ValueError("Deshacer requiere revisor humano")
    store = load_store(path, run_id=run_id, run_version=run_version)
    target = next((row for row in store["decisions"] if row["decision_id"] == decision_id), None)
    if target is None:
        raise ValueError(f"No existe la decisión {decision_id}")
    if not target.get("active"):
        raise ValueError(f"La decisión {decision_id} no está activa")
    timestamp = undone_at or _now()
    target["active"] = False
    target["undone"] = True
    target["undone_at"] = timestamp
    target["undone_by"] = reviewer
    restored = None
    if target.get("supersedes"):
        previous = next((row for row in store["decisions"]
                         if row["decision_id"] == target["supersedes"]), None)
        if previous is not None and not previous.get("undone"):
            previous["active"] = True
            previous.pop("superseded_by", None)
            previous["reactivated_at"] = timestamp
            restored = previous
    store["history"].append({
        "action": "undo", "decision_id": decision_id, "journey_number": target["journey_number"],
        "reviewer": reviewer, "at": timestamp,
        "restored": restored["decision_id"] if restored else None,
    })
    save_store(path, store)
    return {"undone": target, "restored": restored}


def current_decisions(store):
    active = {}
    for decision in store.get("decisions", []):
        if decision.get("active"):
            active[int(decision["journey_number"])] = decision
    return active


def apply_decisions(cases, store):
    """Adjunta la decisión activa sin modificar los datos de origen."""
    active = current_decisions(store)
    applied = []
    for case in cases:
        copied = dict(case)
        decision = active.get(int(case["journey_number"]))
        copied["decision"] = decision
        copied["reviewed"] = bool(decision and decision.get("reviewed") is True)
        copied["review_status"] = decision["decision"] if decision else "pending"
        copied["reviewer"] = decision["reviewer"] if decision else ""
        applied.append(copied)
    return applied

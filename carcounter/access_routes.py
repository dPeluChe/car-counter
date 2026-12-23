from carcounter.geometry import point_to_line_side
from carcounter.geometry_validation import finite_point


def zone_role_errors(zones, roles):
    if not roles:
        return []
    if not isinstance(roles, dict):
        return ["zone_roles debe ser un objeto"]
    errors = []
    if set(roles) != set(zones):
        errors.append("Asigna entrada, salida o tránsito a todas las zonas")
    kinds = set()
    for name, spec in roles.items():
        if not isinstance(spec, dict):
            errors.append(f"Rol inválido en {name}")
            continue
        role = spec.get("role")
        if role not in ("entry", "exit", "transit"):
            errors.append(f"{name}: role debe ser entry, exit o transit")
        elif role != "transit":
            kinds.add(role)
        access = spec.get("access")
        if role in ("entry", "exit") and (not isinstance(access, str) or not access.strip()):
            errors.append(f"{name}: indica el nombre del acceso")
        for optional in ("lane", "direction"):
            if optional in spec and not isinstance(spec.get(optional), str):
                errors.append(f"{name}: {optional} debe ser texto")
        line = spec.get("line")
        if line is not None and not (role == "entry" and spec.get("direction") and isinstance(line, (list, tuple))
                                     and len(line) == 2 and all(map(finite_point, line))):
            errors.append(f"{name}: line requiere una entrada con dos puntos y direction")
        exits = spec.get("exits")
        if exits is not None and not (role == "entry" and isinstance(exits, list) and exits and all(
                isinstance(roles.get(code), dict) and roles[code].get("role") == "exit" for code in exits)):
            errors.append(f"{name}: exits requiere una entrada y al menos una salida existente")
    if kinds != {"entry", "exit"}:
        errors.append("Se requiere al menos una entrada y una salida")
    return errors


def _entry_crossed(counter, track_id, zone):
    """Con línea marcada, salir de la zona por atrás o por un lado (temblor en la fila) no es entrar."""
    role = counter.zone_roles.get(zone, {})
    line, vector = role.get("line"), counter._dir_vectors.get(role.get("direction"))
    if not line or vector is None:
        return True
    (ax, ay), (bx, by) = line
    x, y = counter.trails[track_id][-1]
    ahead = point_to_line_side(x, y, ax, ay, bx, by)
    forward = point_to_line_side(ax + vector[0], ay + vector[1], ax, ay, bx, by)
    return ahead * forward > 0


def _direction_exit_state(counter, track_id, zone):
    """compatible/reverse/pending según el vector calibrado de la salida.

    Sin vector la regla es geométrica (compatible). Con vector, el destino
    queda pendiente hasta que el desplazamiento dentro de la zona alcanza
    5 px; solo entonces se separa compatible de contrario. El segmento usa
    las posiciones contiguas en la zona desde el primer punto disponible,
    de modo que un vehículo que entra bien y luego se detiene conserva la
    evidencia de su avance. Un hueco rompe esa evidencia: lo anterior no
    dice hacia dónde se mueve ahora (sexto review).
    """
    reference = counter.zone_roles.get(zone, {}).get("direction")
    vector = counter._dir_vectors.get(reference)
    if vector is None:
        return "compatible"
    vx, vy = vector
    expected_norm = (vx * vx + vy * vy) ** 0.5
    trail = counter.trails.get(track_id)
    if expected_norm <= 0 or not trail or len(trail) < 2:
        return "pending"
    contiguous = counter._track_observations.get(track_id, {}).get("contiguous", len(trail))
    segment = []
    for position in reversed(list(trail)[-contiguous:]):
        if counter.get_zone_for_point(position[0], position[1]) == zone:
            segment.insert(0, position)
        else:
            break
    if len(segment) < 2:
        return "pending"
    dx = segment[-1][0] - segment[0][0]
    dy = segment[-1][1] - segment[0][1]
    movement_norm = (dx * dx + dy * dy) ** 0.5
    if movement_norm < 5:
        return "pending"
    projection = (dx * vx + dy * vy) / (movement_norm * expected_norm)
    return "compatible" if projection >= -0.25 else "reverse"


def update_access_route(counter, track_id, zone, cls_name):
    info = counter.tracks_info.get(track_id)
    if info is None:
        counter.total_vehicles_ever += 1
        info = dict(state="new", origin=None, **{"class": cls_name},
                    zone_frames=0, dest_zone=None, dest_frames=0)
        counter.tracks_info[track_id] = info
    info["last_seen_frame"] = counter.frame_count
    if info["state"] == "done":
        return
    role = counter.zone_roles.get(zone, {}).get("role")
    if info["state"] in ("new", "origin"):
        if info["state"] == "origin" and zone == info["origin"]:
            info["zone_frames"] += 1
            return
        if info["state"] == "origin" and info["zone_frames"] >= counter.min_origin_frames:
            if not _entry_crossed(counter, track_id, info["origin"]):
                return
            info["state"] = "transit"
        elif role == "entry":
            info.update(state="origin", origin=zone, zone_frames=1)
            return
        else:
            info.update(state="new", origin=None, zone_frames=0)
            return
    allowed = counter.zone_roles.get(info["origin"], {}).get("exits")
    if role != "exit" or (allowed is not None and zone not in allowed):
        info.update(dest_zone=None, dest_frames=0)
        return
    direction_state = _direction_exit_state(counter, track_id, zone)
    if direction_state == "reverse":
        info.update(dest_zone=None, dest_frames=0)
        return
    if zone == info["dest_zone"]:
        info["dest_frames"] += 1
    else:
        info.update(dest_zone=zone, dest_frames=1)
    if direction_state == "pending":
        return
    if info["dest_frames"] >= counter.min_dest_frames:
        counter._register_route(track_id, info["origin"], zone, info["class"])

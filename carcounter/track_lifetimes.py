"""Periodos de vida de los IDs del tracker.

Un ID liberado por la purga que reaparece es otro vehículo: recibe un ID propio
y evento, recorrido y CSV quedan separados. Los trackers numeran desde cero
hacia arriba; los reutilizados son negativos, -(ID * 10000 + periodo), y nunca
coinciden con un ID original.
"""

from __future__ import annotations

PERIODS_PER_ID = 10_000
PURGE_INTERVAL_FRAMES = 120
MAX_MISSING_FRAMES = 200


def lifetime_id(original, period):
    """ID publicado para un periodo; el primero conserva el del tracker."""
    if original < 0 or not 0 <= period < PERIODS_PER_ID:
        raise ValueError(f"ID {original} o periodo {period} fuera de rango")
    return original if period == 0 else -(original * PERIODS_PER_ID + period)


def original_id(track_id):
    """(ID del tracker, periodo) de un ID publicado."""
    track_id = int(track_id)
    return (track_id, 0) if track_id >= 0 else divmod(-track_id, PERIODS_PER_ID)


class TrackLifetimes:
    def __init__(self):
        self._periods = {}

    def retire(self, track_id):
        original, period = original_id(track_id)
        self._periods[original] = max(period + 1, self._periods.get(original, 0))

    def resolve(self, track_id):
        """ID del periodo vigente; uno ya resuelto (negativo) se conserva."""
        if track_id < 0 or track_id not in self._periods:
            return track_id
        return lifetime_id(int(track_id), self._periods[track_id])

    def resolve_boxes(self, tracked_boxes):
        """Cajas con ID vigente y una sola por ID: gana el menor (y, x), como en el replay."""
        boxes = [(*box[:4], self.resolve(box[4]), *box[5:]) for box in tracked_boxes]
        chosen = {}
        for box in boxes:
            x1, y1, x2, y2, track_id = box[:5]
            key = ((y1 + y2) // 2, (x1 + x2) // 2)
            if track_id not in chosen or key < chosen[track_id][0]:
                chosen[track_id] = (key, box)
        return [box for box in boxes if chosen[box[4]][1] is box]


def purged_between(last_frame, frame):
    """Si la purga periódica liberó el ID entre dos observaciones suyas."""
    expired = last_frame + MAX_MISSING_FRAMES + 1
    tick = -(-expired // PURGE_INTERVAL_FRAMES) * PURGE_INTERVAL_FRAMES
    return tick < frame

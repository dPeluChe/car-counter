"""Periodos de vida de los IDs del tracker.

Un ID liberado por la purga que reaparece es otro vehículo: recibe un ID propio
(``ID + LIFETIME_OFFSET * periodo``) y evento, recorrido y CSV quedan separados.
"""

from __future__ import annotations

LIFETIME_OFFSET = 1_000_000
PURGE_INTERVAL_FRAMES = 120
MAX_MISSING_FRAMES = 200


class TrackLifetimes:
    def __init__(self):
        self._periods = {}

    def retire(self, track_id):
        raw = int(track_id) % LIFETIME_OFFSET
        self._periods[raw] = int(track_id) // LIFETIME_OFFSET + 1

    def resolve(self, track_id):
        """ID del periodo vigente; un ID ya resuelto se conserva."""
        raw = int(track_id) % LIFETIME_OFFSET
        period = self._periods.get(raw)
        return track_id if period is None else max(int(track_id), raw + LIFETIME_OFFSET * period)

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

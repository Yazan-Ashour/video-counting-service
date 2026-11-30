"""Line crossing logic that counts each tracked object at most once."""

import math


class LineCounter:
    """Counts objects crossing a line segment, per class and direction.

    An object is counted when its anchor point moves from one side of the
    line to the other. A dead band around the line ignores jitter, and each
    track ID is counted only once, so objects stopping on the line or
    oscillating across it are not counted twice. Moving along a line drawn
    left to right, "in" means crossing toward the lower side of the image.
    Swap the two line points to invert the direction.
    """

    def __init__(self, start, end, class_names, dead_band=4.0):
        self.start = start
        self.end = end
        self.dead_band = dead_band
        self.length = math.hypot(end[0] - start[0], end[1] - start[1])
        self.last_side = {}
        self.counted = set()
        self.totals = {name: {"in": 0, "out": 0} for name in class_names}
        self.events = []

    def _signed_distance(self, point):
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        cross = dx * (point[1] - self.start[1]) - dy * (point[0] - self.start[0])
        return cross / self.length

    def _within_segment(self, point):
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        projection = (
            (point[0] - self.start[0]) * dx + (point[1] - self.start[1]) * dy
        ) / (self.length ** 2)
        return 0.0 <= projection <= 1.0

    def update(self, track_id, class_name, point, timestamp):
        """Register a track position and return the crossing event, if any."""
        distance = self._signed_distance(point)
        if abs(distance) <= self.dead_band:
            return None

        side = 1 if distance > 0 else -1
        previous = self.last_side.get(track_id)
        self.last_side[track_id] = side

        if previous is None or previous == side or track_id in self.counted:
            return None
        if not self._within_segment(point):
            return None

        direction = "in" if side > 0 else "out"
        self.counted.add(track_id)
        self.totals[class_name][direction] += 1
        event = {
            "track_id": track_id,
            "class": class_name,
            "direction": direction,
            "time_seconds": round(timestamp, 2),
        }
        self.events.append(event)
        return event
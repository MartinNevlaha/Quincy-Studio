"""Plan repeatable, button-paced drawing steps from an existing motor path."""

from bisect import bisect_left
from math import ceil, dist

from quincy_formats import PmdDrawing, PmdSegment
from quincy_formats.kinematics import angles_to_coord
from quincy_studio.content.models import StepSpec


# Use at most ten pauses, as on the original cat card. A long pen-down
# contour can still be several teaching steps. Never draw a pen-up jump.
MAX_STEPS = 10
_STEP_CM = 6.0
_ORDINALS = ("Prvý", "Druhý", "Tretí", "Štvrtý", "Piaty", "Šiesty", "Siedmy", "Ôsmy", "Deviaty", "Desiaty")


def _paper(point):
    x, y = angles_to_coord(point.left_angle_deg, point.right_angle_deg)
    return -x, y


def _parts(drawing):
    groups = []
    for segment in drawing.segments:
        points = segment.points
        if not points:
            continue
        xy = [_paper(p) for p in points]
        lengths = [0.0]
        for a, b in zip(xy, xy[1:]):
            lengths.append(lengths[-1] + dist(a, b))
        total = lengths[-1]
        count = max(1, ceil(total / _STEP_CM))
        if len(drawing.segments) == 1 and len(points) >= 3 and total > 0:
            count = max(2, count)
        count = min(count, MAX_STEPS, max(1, len(points) - 1))
        start = 0
        for index in range(1, count + 1):
            end = len(points) - 1
            if index < count:
                split = bisect_left(lengths, total * index / count)
                end = min(max(start + 1, split), end - (count - index))
            # Repeat only the shared endpoint. Both adjacent edges survive.
            groups.append(([PmdSegment(points[start:end + 1])], lengths[end] - lengths[start]))
            start = end
    while len(groups) > MAX_STEPS:
        # Combine adjacent short details without joining separate strokes.
        i = min(range(len(groups) - 1), key=lambda k: groups[k][1] + groups[k + 1][1])
        (a, left), (b, right) = groups[i:i + 2]
        groups[i:i + 2] = [(a + b, left + right)]
    return groups


def _instruction(segments, length, bounds):
    if len(segments) > 1:
        return "Doplň tieto malé detaily. Medzi čiarami zdvihni ceruzku."
    points = segments[0].points
    if len(points) == 1 or length < 0.06:
        return "Urob malú bodku."
    start, end = _paper(points[0]), _paper(points[-1])
    if dist(start, end) < min(0.25, length * 0.15):
        return "Obíď tento tvar a vráť sa na začiatok čiary."
    dx, dy = end[0] - start[0], end[1] - start[1]
    direction = ("doprava" if dx > 0 else "doľava") if abs(dx) >= abs(dy) else ("nadol" if dy > 0 else "nahor")
    if length <= 1.25:
        return f"Potiahni krátku čiaru {direction}."
    if dist(start, end) > length * 0.96:
        return f"Veď rovnú čiaru {direction}."
    if length > 2 * dist(start, end):
        left, top, width, height = bounds
        x, y = _paper(points[len(points) // 2])
        location = ("hore" if y < top + height / 3 else "dole" if y > top + 2 * height / 3 else
                    "vľavo" if x < left + width / 3 else "vpravo" if x > left + 2 * width / 3 else "uprostred")
        return f"Sleduj, ako sa čiara {location} stáča. Skús ju napodobniť."
    return f"Teraz veď oblúk {direction}."


def drawing_steps(drawing: PmdDrawing, title: str, key: str) -> tuple[StepSpec, ...]:
    """Plan a separate P/SND, D/PMD and B/button block for every part."""
    groups = _parts(drawing)
    if not groups:
        raise ValueError("Kresba nemá žiadne ťahy.")
    xs, ys = zip(*(_paper(p) for s in drawing.segments for p in s.points))
    bounds = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    intro = {
        "snake": "Nakreslíme si hada. Začni jeho obrysom.",
        "saint_nicholas": "Nakreslíme si Mikuláša. Spoznáš ho podľa dlhej bielej brady.",
        "cat": "Nakreslíme si mačku. Najprv sleduj jej obrys.",
        "dog": "Nakreslíme si psíka. Začni prvou čiarou.",
        "apple": "Nakreslíme si jablko. Všimni si jeho tvar.",
        "house": "Nakreslíme si dom. Priprav si ceruzku.",
    }.get(key, f"Dnešný obrázok má názov {title}. Začneme prvou čiarou.")
    steps = []
    for index, (segments, length) in enumerate(groups):
        instruction = _instruction(segments, length, bounds)
        if index == 0:
            prompt = f"{intro} {instruction}"
        elif index == len(groups) - 1:
            prompt = f"Posledný krok. {instruction} Obrázok je hotový."
        else:
            prompt = f"{_ORDINALS[index]} krok. {instruction}"
        steps.append(StepSpec(prompt, PmdDrawing(drawing.source, tuple(segments))))
    return tuple(steps)

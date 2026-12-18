"""Collision rules for a layout.

Elements turned by a multiple of 90 degrees use integers (half-centimetres), so edges compare
exactly. Any other angle uses the real rotated rectangle and a separating-axis test.
"""

import math
from itertools import combinations

from app.modules.venue.schemas import Element, LayoutDocument

# A walkway may cross these; everything else may only touch edges.
WALKABLE = {"WALKWAY", "ENTRANCE", "EXIT", "WAITING_AREA"}


def units(metres: float) -> int:
    return round(metres * 100) * 2


TOLERANCE = 1e-6  # metres; far below the 0.01 m grid, so touching edges still count as touching


def quarter_turns(element: Element) -> bool:
    return element.rotation_deg % 90 == 0


def box(element: Element) -> tuple[int, int, int, int]:
    """left, top, right, bottom after a quarter turn about the element's centre."""
    x, y = units(element.x_m), units(element.y_m)
    width, height = units(element.width_m), units(element.height_m)
    if element.rotation_deg % 180 == 90:
        x, y = x + (width - height) // 2, y + (height - width) // 2
        width, height = height, width
    return x, y, x + width, y + height


def corners(element: Element) -> list[tuple[float, float]]:
    """The four corners in metres after turning clockwise (y points down) about the centre."""
    cx, cy = element.x_m + element.width_m / 2, element.y_m + element.height_m / 2
    angle = math.radians(element.rotation_deg)
    cos, sin = math.cos(angle), math.sin(angle)
    result = []
    for dx, dy in (
        (-element.width_m / 2, -element.height_m / 2),
        (element.width_m / 2, -element.height_m / 2),
        (element.width_m / 2, element.height_m / 2),
        (-element.width_m / 2, element.height_m / 2),
    ):
        result.append((cx + dx * cos - dy * sin, cy + dx * sin + dy * cos))
    return result


def shape_bounds(element: Element) -> tuple[float, float, float, float]:
    points = corners(element)
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def separated(first: list, second: list) -> bool:
    """True when some edge direction splits the shapes; touching counts as separated."""
    for polygon in (first, second):
        for index in range(4):
            (x1, y1), (x2, y2) = polygon[index], polygon[(index + 1) % 4]
            axis = (y1 - y2, x2 - x1)
            one = [axis[0] * x + axis[1] * y for x, y in first]
            two = [axis[0] * x + axis[1] * y for x, y in second]
            scale = math.hypot(*axis) or 1.0
            if max(one) <= min(two) + TOLERANCE * scale or max(two) <= min(one) + TOLERANCE * scale:
                return True
    return False


def may_overlap(first: str, second: str) -> bool:
    return "WALKWAY" in (first, second) and {first, second} <= WALKABLE


def issue(code: str, message: str, field: str, *elements: Element) -> dict:
    return {
        "code": code,
        "element_ids": [str(element.id) for element in elements],
        "field": field,
        "message": message,
    }


def validate(layout: LayoutDocument) -> list[dict]:
    issues, boxes, codes = [], [], {}
    width, height = units(layout.width_m), units(layout.height_m)
    for index, element in enumerate(layout.elements):
        field = f"elements.{index}"
        if element.code:
            if element.code in codes:
                issues.append(
                    issue(
                        "DUPLICATE_CODE",
                        f"Code {element.code} is used twice.",
                        f"{field}.code",
                        codes[element.code],
                        element,
                    )
                )
            codes.setdefault(element.code, element)
        if element.width_m <= 0 or element.height_m <= 0:
            issues.append(
                issue("INVALID_DIMENSIONS", "Width and height must be above 0.", field, element)
            )
            continue
        if quarter_turns(element):
            left, top, right, bottom = bounds = box(element)
            outside = left < 0 or top < 0 or right > width or bottom > height
        else:
            bounds = None
            left, top, right, bottom = shape_bounds(element)
            limit_x, limit_y = layout.width_m, layout.height_m
            outside = (
                left < -TOLERANCE
                or top < -TOLERANCE
                or right > limit_x + TOLERANCE
                or bottom > limit_y + TOLERANCE
            )
        if outside:
            issues.append(issue("OUT_OF_BOUNDS", "Outside the venue.", field, element))
        boxes.append((element, bounds))
    for (first, a), (second, b) in combinations(boxes, 2):
        if a is not None and b is not None:
            overlaps = a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
        else:
            overlaps = not separated(corners(first), corners(second))
        if overlaps and not may_overlap(first.kind, second.kind):
            issues.append(issue("OVERLAP", "Elements overlap.", "elements", first, second))
    if not any(element.kind == "STALL" for element in layout.elements):
        issues.append(issue("MISSING_REQUIREMENT", "Add at least one stall.", "elements"))
    if not any(e.kind == "LOADING_BAY" and e.properties["active"] for e in layout.elements):
        issues.append(
            issue("MISSING_REQUIREMENT", "Add at least one active loading bay.", "elements")
        )
    return issues

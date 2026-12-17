"""Collision rules for a layout. Uses integers (half-centimetres) so edges compare exactly."""

from itertools import combinations

from app.modules.venue.schemas import Element, LayoutDocument

# A walkway may cross these; everything else may only touch edges.
WALKABLE = {"WALKWAY", "ENTRANCE", "EXIT", "WAITING_AREA"}


def units(metres: float) -> int:
    return round(metres * 100) * 2


def box(element: Element) -> tuple[int, int, int, int]:
    """left, top, right, bottom after rotating about the element's centre."""
    x, y = units(element.x_m), units(element.y_m)
    width, height = units(element.width_m), units(element.height_m)
    if element.rotation_deg == 90:
        x, y = x + (width - height) // 2, y + (height - width) // 2
        width, height = height, width
    return x, y, x + width, y + height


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
        left, top, right, bottom = bounds = box(element)
        if left < 0 or top < 0 or right > width or bottom > height:
            issues.append(issue("OUT_OF_BOUNDS", "Outside the venue.", field, element))
        boxes.append((element, bounds))
    for (first, a), (second, b) in combinations(boxes, 2):
        overlaps = a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
        if overlaps and not may_overlap(first.kind, second.kind):
            issues.append(issue("OVERLAP", "Elements overlap.", "elements", first, second))
    if not any(element.kind == "STALL" for element in layout.elements):
        issues.append(issue("MISSING_REQUIREMENT", "Add at least one stall.", "elements"))
    if not any(e.kind == "LOADING_BAY" and e.properties["active"] for e in layout.elements):
        issues.append(
            issue("MISSING_REQUIREMENT", "Add at least one active loading bay.", "elements")
        )
    return issues

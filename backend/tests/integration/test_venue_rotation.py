import pytest

from tests.conftest import bearer
from tests.integration.test_venue import (
    BAY,
    STALL,
    bay,
    codes,
    element,
    layout,
    path,
    publish,
    save,
)


def bar(x, y, angle, w=8, h=0.5):
    return element("OBSTACLE", None, x, y, w, h, rotation_deg=angle)


@pytest.mark.parametrize(
    "extra,expected",
    [
        # A 6x2 block turned 45 degrees about its centre fits well inside the venue.
        ([element("OBSTACLE", None, 14, 8, 6, 2, rotation_deg=45)], []),
        # Flat against the bottom edge it fits; turned 45 degrees its corner leaves the venue.
        ([element("OBSTACLE", None, 0, 22, 6, 2)], []),
        ([element("OBSTACLE", None, 0, 22, 6, 2, rotation_deg=45)], ["OUT_OF_BOUNDS"]),
        # 180 and 270 are the same shapes as 0 and 90.
        ([element("OBSTACLE", None, 10, 0, 6, 2, rotation_deg=180)], []),
        ([element("OBSTACLE", None, 10, 0, 6, 2, rotation_deg=270)], ["OUT_OF_BOUNDS"]),
        # A thin bar on the diagonal: its bounding box reaches a block that the bar misses.
        ([bar(6, 9.75, 45), element("OBSTACLE", None, 11.5, 7.5, 1, 1)], []),
        # The same block placed on the diagonal does overlap it.
        ([bar(6, 9.75, 45), element("OBSTACLE", None, 11.5, 11.5, 1, 1)], ["OVERLAP"]),
        # Two bars crossing at an angle overlap; parallel ones apart do not.
        ([bar(6, 14, 30), bar(6, 14, 120)], ["OVERLAP"]),
        ([bar(6, 14, 30), bar(6, 17, 30)], []),
    ],
)
def test_free_rotation_uses_the_real_shape(api, extra, expected):
    event = api.event()
    assert codes(api, event, element(), bay(), *extra) == expected


def test_a_stall_turned_to_any_angle_keeps_its_size_and_publishes(api):
    event = api.event()
    document = layout(
        element(id=STALL, x=10, y=8, w=3, h=2, rotation_deg=30.5),
        element("LOADING_BAY", "B01", 20, 15, 5, 3, id=BAY),
    )
    saved = save(api, event, document)
    assert saved.status_code == 200 and saved.json()["valid"] is True, saved.text
    assert saved.json()["layout"]["elements"][0]["rotation_deg"] == 30.5
    assert publish(api, event, 1).status_code == 200
    venue = api.http.get(path(event, "/venue"), headers=bearer()).json()
    stall = next(e for e in venue["elements"] if e["id"] == STALL)
    assert (stall["width_m"], stall["height_m"], stall["rotation_deg"]) == (3, 2, 30.5)


def test_whole_quarter_turns_still_use_exact_edges(api):
    event = api.event()
    touching = element("OBSTACLE", None, 5, 2, 3, 3, rotation_deg=90.0)  # a square: same box
    assert codes(api, event, element(), bay(), touching) == []
    nudged = element("OBSTACLE", None, 4.99, 2, 3, 3, rotation_deg=90)
    assert codes(api, event, element(), bay(), nudged) == ["OVERLAP"]

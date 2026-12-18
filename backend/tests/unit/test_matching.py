from app.modules.allocation.matching import match, problems


def vendor(width=3, length=3, electricity=False, water=False, category="CRAFT"):
    return {
        "width": width,
        "length": length,
        "electricity": electricity,
        "water": water,
        "category": category,
    }


def space(width=3, length=3, electricity=False, water=False, categories=()):
    return {
        "width": width,
        "length": length,
        "electricity": electricity,
        "water": water,
        "categories": list(categories),
    }


def test_footprint_fits_in_either_orientation():
    assert problems(vendor(2, 5), space(5, 2)) == []
    assert problems(vendor(4, 4), space(5, 2)) == ["TOO_SMALL"]


def test_every_missing_need_is_named():
    assert problems(vendor(electricity=True, water=True), space(categories=["FOOD"])) == [
        "MISSING_ELECTRICITY",
        "MISSING_WATER",
        "CATEGORY_NOT_ALLOWED",
    ]


def test_matching_is_maximum_not_greedy():
    # A greedy choice could give "flexible" the only powered stall and strand "needy".
    vendors = {"flexible": vendor(), "needy": vendor(electricity=True)}
    stalls = {"powered": space(electricity=True), "plain": space()}
    for seed in range(20):
        assert match(vendors, stalls, seed) == {"needy": "powered", "flexible": "plain"}


def test_same_seed_same_result():
    vendors = {str(i): vendor() for i in range(6)}
    stalls = {f"s{i}": space() for i in range(4)}
    assert match(vendors, stalls, 7) == match(vendors, stalls, 7)
    assert len(match(vendors, stalls, 7)) == 4
    assert len({tuple(sorted(match(vendors, stalls, seed))) for seed in range(30)}) > 1

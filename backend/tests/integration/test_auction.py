import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.worker.__main__ import run_once
from tests.conftest import bearer
from tests.integration.helpers import (
    add_vendor,
    current,
    finalize,
    participant,
    preview,
    publish_venue,
    stall,
    url,
)

MIN_BID = 100_000
STEP = 50_000


def when(seconds):
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()


def stall_id(n):
    return f"00000000-0000-4000-8000-0000000004{n:02x}"


def bidding(api, premium=2, standard=2, vendors=3, **extra):
    """An onboarding event with premium stalls first, then standard ones, and confirmed vendors
    who have asked for premium. Returns the event, premium stall ids, standard ids, vendor ids."""
    event = api.event(**extra)
    layout = [
        stall(
            stall_id(n),
            f"P{n}",
            2 + 5 * n,
            stall_class="PREMIUM" if n < premium else "STANDARD",
            **({"min_bid_paise": MIN_BID} if n < premium else {}),
        )
        for n in range(premium + standard)
    ]
    publish_venue(api, event, layout)
    ids = [add_vendor(api, event, f"Vendor {n}") for n in range(vendors)]
    for vendor in ids:
        client, headers = participant(api, event, "VENDOR", vendor)
        reply = client.post(
            url(event, f"/vendors/{vendor}/allocation-preference"),
            json={"preference": "PREMIUM"},
            headers=headers,
        )
        assert reply.status_code == 200, reply.text
    premiums = [stall_id(n) for n in range(premium)]
    standards = [stall_id(n) for n in range(premium, premium + standard)]
    return event, premiums, standards, ids


def configure(api, event, open_at=-60, close_at=3600, confirm_at=7200, step=STEP):
    return api.http.put(
        url(event, "/auction"),
        json={
            "open_at": when(open_at),
            "close_at": when(close_at),
            "confirmation_deadline": when(confirm_at),
            "min_increment_paise": step,
        },
        headers=bearer(),
    )


def open_auction(api, event, **times):
    assert configure(api, event, **times).status_code == 200
    reply = api.http.post(
        url(event, "/auction/open"),
        json={"expected_revision": current(api, event)["planning_revision"]},
        headers=bearer(),
    )
    assert reply.status_code == 200, reply.text
    return reply.json()


def bid(api, event, vendor, stall, amount, key=None):
    client, headers = participant(api, event, "VENDOR", vendor)
    return client.post(
        url(event, "/auction/bids"),
        json={"stall_id": stall, "amount_paise": amount},
        headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
    )


def view(api, event):
    return api.http.get(url(event, "/auction"), headers=bearer()).json()


def move_deadline(api, column, seconds):
    with api.app.state.sessions.begin() as session:
        session.execute(
            text(f"update auctions set {column} = now() + make_interval(secs => :s)"),
            {"s": seconds},
        )


def close(api, event):
    return api.http.post(url(event, "/auction/close"), json={}, headers=bearer())


def allocations(api, event):
    return api.http.get(url(event, "/allocations"), headers=bearer()).json()["items"]


def notifications(api, event, vendor):
    client, _ = participant(api, event, "VENDOR", vendor)
    return [n["kind"] for n in client.get(url(event, "/notifications")).json()["items"]]


def messages(api, event, vendor, kind):
    client, _ = participant(api, event, "VENDOR", vendor)
    items = client.get(url(event, "/notifications")).json()["items"]
    return [n["payload"].get("message") for n in items if n["kind"] == kind]


def money(paise):
    return f"₹{paise // 100:,}"


def run_worker(api):
    while run_once(api.app.state.sessions, api.app.state.settings):
        pass


def won(api, event, first, second):
    """first leads P0 at the minimum bid, second outbids; close; return the P0 allocation."""
    open_auction(api, event)
    assert bid(api, event, first, stall_id(0), MIN_BID).status_code == 200
    assert bid(api, event, second, stall_id(0), MIN_BID + STEP).status_code == 200
    move_deadline(api, "close_at", -5)
    assert close(api, event).status_code == 200
    return next(a for a in allocations(api, event) if a["source"] == "PREMIUM")


def test_without_an_auction_everything_says_so(api):
    event = api.event()
    assert view(api, event) == {"status": "DISABLED"}
    bodies = {
        "open": {"expected_revision": current(api, event)["planning_revision"]},
        "close": {},
        "cancel": {"reason": "Not needed"},
    }
    for action, body in bodies.items():
        reply = api.http.post(url(event, f"/auction/{action}"), json=body, headers=bearer())
        assert reply.status_code == 409 and reply.json()["error"]["code"] == "NO_AUCTION"


def test_setting_up_the_auction_is_checked(api):
    event, _, _, (vendor, *_) = bidding(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    forbidden = client.put(url(event, "/auction"), json={}, headers=headers)
    assert forbidden.status_code == 403
    backwards = configure(api, event, open_at=100, close_at=50)
    assert backwards.status_code == 422
    too_early = configure(api, event, close_at=500, confirm_at=400)
    assert too_early.status_code == 422
    free = api.http.put(
        url(event, "/auction"),
        json={
            "open_at": when(0),
            "close_at": when(60),
            "confirmation_deadline": when(120),
            "min_increment_paise": 0,
        },
        headers=bearer(),
    )
    assert free.status_code == 422
    assert configure(api, event).json()["status"] == "DRAFT"
    again = configure(api, event, step=75_000).json()
    assert again["min_increment_paise"] == 75_000 and view(api, event)["status"] == "DRAFT"


def test_opening_needs_a_premium_stall_and_a_future_close(api):
    event, *_ = bidding(api, premium=0)
    configure(api, event)
    body = {"expected_revision": current(api, event)["planning_revision"]}
    none = api.http.post(url(event, "/auction/open"), json=body, headers=bearer())
    assert none.status_code == 409 and none.json()["error"]["code"] == "NO_PREMIUM_STALLS"
    event, *_ = bidding(api)
    configure(api, event, close_at=-10, confirm_at=60)
    late = api.http.post(
        url(event, "/auction/open"),
        json={"expected_revision": current(api, event)["planning_revision"]},
        headers=bearer(),
    )
    assert late.status_code == 422
    stale = api.http.post(
        url(event, "/auction/open"), json={"expected_revision": 0}, headers=bearer()
    )
    assert stale.status_code == 409


def test_opening_flags_a_shortage_of_standard_stalls(api):
    event, _, _, _ = bidding(api, premium=2, standard=0, vendors=3)
    opened = open_auction(api, event)
    assert opened["status"] == "OPEN"
    assert opened["warnings"] == ["STANDARD_CAPACITY_SHORT"]


def test_a_bid_must_beat_the_minimum_then_the_leader_by_the_step(api):
    event, (p0, p1), _, (a, b, _) = bidding(api)
    open_auction(api, event)
    low = bid(api, event, a, p0, MIN_BID - 1)
    assert low.status_code == 409 and low.json()["error"]["code"] == "BID_TOO_LOW"
    first = bid(api, event, a, p0, MIN_BID)
    assert first.status_code == 200, first.text
    summary = first.json()["summary"]
    assert summary["my_status"] == "LEADING" and summary["highest_bid_paise"] == MIN_BID
    assert summary["minimum_next_bid_paise"] == MIN_BID + STEP
    tie = bid(api, event, b, p0, MIN_BID)
    assert tie.status_code == 409 and tie.json()["error"]["code"] == "BID_TOO_LOW"
    short = bid(api, event, b, p0, MIN_BID + STEP - 1)
    assert short.status_code == 409
    beat = bid(api, event, b, p0, MIN_BID + STEP)
    assert beat.status_code == 200 and beat.json()["summary"]["my_status"] == "LEADING"
    mine = participant(api, event, "VENDOR", a)[0].get(url(event, "/auction")).json()
    seen = next(s for s in mine["stalls"] if s["stall_id"] == p0)
    assert seen["my_status"] == "OUTBID" and seen["highest_bid_paise"] == MIN_BID + STEP
    assert "AUCTION_OUTBID" in notifications(api, event, a)
    (outbid,) = messages(api, event, a, "AUCTION_OUTBID")
    code = seen["code"]
    top = money(MIN_BID + STEP)
    assert outbid == f"You were outbid on stall {code}. The highest bid is now {top}."
    # losing bids never come back by themselves, but the vendor may bid elsewhere
    elsewhere = bid(api, event, a, p1, MIN_BID)
    assert elsewhere.status_code == 200


def test_a_vendor_leads_on_one_stall_only_but_may_raise_their_own_lead(api):
    event, (p0, p1), _, (a, *_) = bidding(api)
    open_auction(api, event)
    assert bid(api, event, a, p0, MIN_BID).status_code == 200
    other = bid(api, event, a, p1, MIN_BID)
    assert other.status_code == 409 and other.json()["error"]["code"] == "ALREADY_LEADING"
    raised = bid(api, event, a, p0, MIN_BID + STEP)
    assert (
        raised.status_code == 200
        and raised.json()["summary"]["highest_bid_paise"] == MIN_BID + STEP
    )
    same = bid(api, event, a, p0, MIN_BID + STEP)
    assert same.status_code == 409 and same.json()["error"]["code"] == "BID_TOO_LOW"
    client, headers = participant(api, event, "VENDOR", a)
    switch = client.post(
        url(event, f"/vendors/{a}/allocation-preference"),
        json={"preference": "STANDARD"},
        headers=headers,
    )
    assert switch.status_code == 409  # no quiet switching while leading


def test_only_eligible_vendors_can_bid_on_stalls_they_can_use(api):
    event, (p0, _), (s0, _), (a, b, _) = bidding(api)
    open_auction(api, event)
    standard = bid(api, event, a, s0, MIN_BID)
    assert standard.status_code == 409 and standard.json()["error"]["code"] == "STALL_UNAVAILABLE"
    unknown = bid(api, event, a, str(uuid.uuid4()), MIN_BID)
    assert unknown.status_code == 409 and unknown.json()["error"]["code"] == "STALL_UNAVAILABLE"
    big = add_vendor(api, event, "Huge", required_width_m=4.5, required_length_m=4.5)
    client, headers = participant(api, event, "VENDOR", big)
    client.post(
        url(event, f"/vendors/{big}/allocation-preference"),
        json={"preference": "PREMIUM"},
        headers=headers,
    )
    cramped = bid(api, event, big, p0, MIN_BID)
    assert cramped.status_code == 409 and cramped.json()["error"]["code"] == "INCOMPATIBLE_STALL"
    client, headers = participant(api, event, "VENDOR", b)
    client.post(
        url(event, f"/vendors/{b}/allocation-preference"),
        json={"preference": "STANDARD"},
        headers=headers,
    )
    declined = bid(api, event, b, p0, MIN_BID)
    assert declined.status_code == 409 and declined.json()["error"]["code"] == "NOT_ELIGIBLE"
    not_yet = add_vendor(api, event, "Unconfirmed", confirmed=False)
    reply = bid(api, event, not_yet, p0, MIN_BID)
    assert reply.status_code in (403, 409)


def test_bids_follow_the_server_clock_not_the_worker(api):
    event, (p0, _), _, (a, *_) = bidding(api)
    open_auction(api, event, open_at=600)  # opens ten minutes from now
    early = bid(api, event, a, p0, MIN_BID)
    assert early.status_code == 409 and early.json()["error"]["code"] == "AUCTION_CLOSED"
    move_deadline(api, "open_at", -60)
    assert bid(api, event, a, p0, MIN_BID).status_code == 200
    move_deadline(api, "close_at", -1)  # the deadline passed; nobody has closed it yet
    late = bid(api, event, a, p0, MIN_BID + STEP)
    assert late.status_code == 409 and late.json()["error"]["code"] == "AUCTION_CLOSED"
    assert view(api, event)["status"] == "OPEN"


def test_a_repeated_bid_has_one_effect(api):
    event, (p0, _), _, (a, b, _) = bidding(api)
    open_auction(api, event)
    first = bid(api, event, a, p0, MIN_BID, key="same")
    again = bid(api, event, a, p0, MIN_BID, key="same")
    assert first.status_code == again.status_code == 200 and first.json() == again.json()
    different = bid(api, event, a, p0, MIN_BID + STEP, key="same")
    assert (
        different.status_code == 409 and different.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    )
    client, headers = participant(api, event, "VENDOR", a)
    missing = client.post(
        url(event, "/auction/bids"), json={"stall_id": p0, "amount_paise": MIN_BID}, headers=headers
    )
    assert missing.status_code == 422
    with api.app.state.sessions.begin() as session:
        count = session.execute(text("select count(*) from bids")).scalar()
    assert count == 1


def test_simultaneous_bids_cannot_create_two_leaders(api):
    event, (p0, p1), _, vendors = bidding(api, vendors=5)

    def go(vendor):
        return bid(api, event, vendor, p0, MIN_BID).status_code

    open_auction(api, event)
    # sign every vendor in first, so the race is only about the bid itself
    for vendor in vendors:
        participant(api, event, "VENDOR", vendor)
    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = sorted(pool.map(go, vendors))
    assert codes == [200, 409, 409, 409, 409]
    with api.app.state.sessions.begin() as session:
        leaders = session.execute(text("select count(*) from bid_leaders")).scalar()
    assert leaders == 1

    client, headers = participant(api, event, "VENDOR", vendors[4])  # one sign-in, two requests

    def two_places(stall):
        return client.post(
            url(event, "/auction/bids"),
            json={"stall_id": stall, "amount_paise": MIN_BID + STEP * 4},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(two_places, (p0, p1)))
    assert codes.count(200) == 1  # one vendor can never lead on two stalls


def test_vendors_see_only_their_own_bids_and_leaders_are_anonymous(api):
    event, (p0, _), _, (a, b, _) = bidding(api)
    open_auction(api, event)
    bid(api, event, a, p0, MIN_BID)
    bid(api, event, b, p0, MIN_BID + STEP)
    client, _ = participant(api, event, "VENDOR", a)
    seen = client.get(url(event, "/auction")).json()
    text_ = str(seen)
    assert b not in text_ and "Vendor 1" not in text_
    assert [s["my_status"] for s in seen["stalls"] if s["stall_id"] == p0] == ["OUTBID"]
    assert all("vendor_id" not in s for s in seen["stalls"])
    boss = view(api, event)
    assert boss["revenue"]["potential_paise"] == MIN_BID + STEP
    assert boss["revenue"]["confirmed_paise"] == 0
    assert boss["bid_count"] == 2
    leader = next(s for s in boss["stalls"] if s["stall_id"] == p0)
    assert "vendor_id" not in leader and leader["highest_bid_paise"] == MIN_BID + STEP


def test_closing_reserves_each_winner_and_waits_for_the_deadline(api):
    event, (p0, p1), _, (a, b, c) = bidding(api)
    open_auction(api, event)
    bid(api, event, a, p0, MIN_BID)
    bid(api, event, b, p0, MIN_BID + STEP)
    bid(api, event, c, p1, MIN_BID)
    early = close(api, event)
    assert early.status_code == 409 and early.json()["error"]["code"] == "AUCTION_STILL_OPEN"
    before = current(api, event)["planning_revision"]
    move_deadline(api, "close_at", -5)
    done = close(api, event)
    assert done.status_code == 200 and done.json()["status"] == "CLOSED"
    held = {x["vendor_id"]: x for x in allocations(api, event)}
    assert set(held) == {b, c}  # the outbid vendor wins nothing, and is never charged
    assert all(x["status"] == "RESERVED" and x["source"] == "PREMIUM" for x in held.values())
    assert held[b]["premium_paise"] == MIN_BID + STEP and held[c]["premium_paise"] == MIN_BID
    assert current(api, event)["planning_revision"] > before
    again = close(api, event)
    assert again.status_code == 200 and again.json() == done.json()
    assert len(allocations(api, event)) == 2
    assert "AUCTION_RESULT" in notifications(api, event, b)
    assert "AUCTION_RESULT" in notifications(api, event, a)
    loser = participant(api, event, "VENDOR", a)[0].get(url(event, "/notifications")).json()
    assert all(b not in str(n) for n in loser["items"])
    late = bid(api, event, a, p0, MIN_BID + 3 * STEP)
    assert late.status_code == 409 and late.json()["error"]["code"] == "AUCTION_CLOSED"


def test_a_winner_confirms_or_declines_and_a_decline_frees_the_stall(api):
    event, (p0, _), (s0, s1), (a, b, c) = bidding(api, vendors=3)
    reservation = won(api, event, a, b)
    path = url(event, f"/allocations/{reservation['id']}/confirm")
    stranger, stranger_headers = participant(api, event, "VENDOR", a)
    assert stranger.post(path, json={"accepted": True}, headers=stranger_headers).status_code == 404
    client, headers = participant(api, event, "VENDOR", b)
    ok = client.post(path, json={"accepted": True}, headers=headers)
    assert ok.status_code == 200 and ok.json()["status"] == "CONFIRMED"
    repeat = client.post(path, json={"accepted": True}, headers=headers)
    assert repeat.status_code == 200 and repeat.json()["status"] == "CONFIRMED"
    flip = client.post(path, json={"accepted": False}, headers=headers)
    assert flip.status_code == 409  # a confirmed stall cannot be handed back this way
    own = client.get(url(event, f"/vendors/{b}/allocation")).json()["allocation"]
    assert own["premium_paise"] == MIN_BID + STEP
    assert own["total_paise"] == current(api, event)["base_fee_paise"] + MIN_BID + STEP

    event, (p0, _), _, (a, b, c) = bidding(api, vendors=3)
    reservation = won(api, event, a, b)
    client, headers = participant(api, event, "VENDOR", b)
    no = client.post(
        url(event, f"/allocations/{reservation['id']}/confirm"),
        json={"accepted": False},
        headers=headers,
    )
    assert no.status_code == 200 and no.json()["status"] == "RELEASED"
    assert [x for x in allocations(api, event) if x["status"] != "RELEASED"] == []
    plan = preview(api, event).json()
    assert {x["source"] for x in plan["assignments"]} == {"STANDARD"}
    assert p0 in {x["stall_id"] for x in plan["assignments"]} or len(plan["assignments"]) == 3


def test_an_unanswered_reservation_expires_back_to_the_standard_pool(api):
    event, _, _, (a, b, _) = bidding(api)
    reservation = won(api, event, a, b)
    move_deadline(api, "confirmation_deadline", -5)
    client, headers = participant(api, event, "VENDOR", b)
    late = client.post(
        url(event, f"/allocations/{reservation['id']}/confirm"),
        json={"accepted": True},
        headers=headers,
    )
    assert late.status_code == 409 and late.json()["error"]["code"] == "CONFIRMATION_EXPIRED"
    assert [x["status"] for x in allocations(api, event) if x["source"] == "PREMIUM"] == [
        "RELEASED"
    ]
    assert "AUCTION_RESULT" in notifications(api, event, b)


def test_the_worker_closes_a_due_auction_and_expires_old_reservations(api):
    event, _, _, (a, b, _) = bidding(api)
    open_auction(api, event)
    bid(api, event, a, stall_id(0), MIN_BID)
    run_worker(api)
    assert view(api, event)["status"] == "OPEN"  # not due yet
    move_deadline(api, "close_at", -5)
    run_worker(api)
    assert view(api, event)["status"] == "CLOSED"
    assert [x["status"] for x in allocations(api, event)] == ["RESERVED"]
    move_deadline(api, "confirmation_deadline", -5)
    run_worker(api)
    assert [x["status"] for x in allocations(api, event)] == ["RELEASED"]


def test_the_organiser_can_confirm_or_release_for_a_vendor(api):
    event, _, _, (a, b, c) = bidding(api)
    reservation = won(api, event, a, b)
    path = url(event, f"/allocations/{reservation['id']}/confirm")
    yes = api.http.post(path, json={"accepted": True}, headers=bearer())
    assert yes.status_code == 200 and yes.json()["status"] == "CONFIRMED"
    other = api.http.post(
        url(event, f"/allocations/{uuid.uuid4()}/confirm"),
        json={"accepted": True},
        headers=bearer(),
    )
    assert other.status_code == 404


def test_allocation_waits_for_the_auction_and_keeps_confirmed_winners(api):
    event, (p0, _), (s0, s1), (a, b, c) = bidding(api, vendors=3)
    open_auction(api, event)
    blocked = preview(api, event)
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "AUCTION_OPEN"
    bid(api, event, a, p0, MIN_BID)
    move_deadline(api, "close_at", -5)
    close(api, event)
    reservation = next(x for x in allocations(api, event) if x["source"] == "PREMIUM")
    plan = preview(api, event).json()
    candidate = {x["vendor_id"]: x for x in plan["assignments"]}
    assert candidate[a]["source"] == "PREMIUM" and candidate[a]["stall_id"] == p0
    unresolved = finalize(api, event, plan)
    assert unresolved.status_code == 409
    assert unresolved.json()["error"]["code"] == "UNRESOLVED_PREMIUM_RESERVATION"
    api.http.post(
        url(event, f"/allocations/{reservation['id']}/confirm"),
        json={"accepted": True},
        headers=bearer(),
    )
    plan = preview(api, event).json()
    assert {x["vendor_id"] for x in plan["assignments"]} == {a, b, c}
    assert sum(x["source"] == "PREMIUM" for x in plan["assignments"]) == 1
    done = finalize(api, event, plan)
    assert done.status_code == 200, done.text
    final = [x for x in allocations(api, event) if x["status"] != "RELEASED"]
    assert len(final) == 3 and len({x["vendor_id"] for x in final}) == 3
    assert [x["status"] for x in final if x["source"] == "PREMIUM"] == ["CONFIRMED"]
    vendors = api.http.get(url(event, "/vendors"), headers=bearer()).json()["items"]
    assert {v["status"] for v in vendors} == {"ALLOCATED"}


def test_cancelling_the_round_returns_everything_to_standard(api):
    event, (p0, p1), _, (a, b, c) = bidding(api)
    open_auction(api, event)
    bid(api, event, a, p0, MIN_BID)
    cancel = api.http.post(
        url(event, "/auction/cancel"), json={"reason": "Too few bidders"}, headers=bearer()
    )
    assert cancel.status_code == 200 and cancel.json()["status"] == "CANCELLED"
    assert view(api, event)["status"] == "CANCELLED"
    assert bid(api, event, a, p0, MIN_BID + STEP).status_code == 409
    assert "AUCTION_RESULT" in notifications(api, event, a)
    again = api.http.post(url(event, "/auction/cancel"), json={"reason": "x"}, headers=bearer())
    assert again.status_code == 200
    plan = preview(api, event).json()
    assert {x["source"] for x in plan["assignments"]} == {"STANDARD"}
    assert configure(api, event).status_code == 200  # a fresh round can be set up
    assert view(api, event)["status"] == "DRAFT"


def test_cancelling_after_closing_releases_only_unconfirmed_reservations(api):
    event, _, _, (a, b, c) = bidding(api)
    open_auction(api, event)
    bid(api, event, a, stall_id(0), MIN_BID)
    bid(api, event, b, stall_id(1), MIN_BID)
    move_deadline(api, "close_at", -5)
    close(api, event)
    first = next(x for x in allocations(api, event) if x["vendor_id"] == a)
    api.http.post(
        url(event, f"/allocations/{first['id']}/confirm"), json={"accepted": True}, headers=bearer()
    )
    cancel = api.http.post(
        url(event, "/auction/cancel"), json={"reason": "Reset"}, headers=bearer()
    )
    assert cancel.status_code == 200
    states = {x["vendor_id"]: x["status"] for x in allocations(api, event)}
    assert states == {a: "CONFIRMED", b: "RELEASED"}


def test_the_venue_is_locked_while_bidding_or_reservations_exist(api):
    event, (p0, _), _, (a, b, _) = bidding(api)

    def republish():
        saved = api.http.get(url(event, "/venue/draft"), headers=bearer()).json()
        draft = api.http.put(
            url(event, "/venue/draft"),
            json={**saved["layout"], "expected_draft_revision": saved["draft_revision"]},
            headers=bearer(),
        )
        assert draft.status_code == 200, draft.text
        return api.http.post(
            url(event, "/venue/publish"),
            json={
                "expected_draft_revision": draft.json()["draft_revision"],
                "expected_revision": current(api, event)["planning_revision"],
            },
            headers=bearer(),
        )

    open_auction(api, event)
    locked = republish()
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "AUCTION_LOCKED"
    bid(api, event, a, p0, MIN_BID)
    move_deadline(api, "close_at", -5)
    close(api, event)
    held = republish()
    assert held.status_code == 409 and held.json()["error"]["code"] == "AUCTION_LOCKED"
    reservation = next(x for x in allocations(api, event) if x["source"] == "PREMIUM")
    api.http.post(
        url(event, f"/allocations/{reservation['id']}/confirm"),
        json={"accepted": False},
        headers=bearer(),
    )
    assert republish().status_code == 200  # nothing is held any more


def test_the_database_allows_one_lead_per_vendor_and_per_stall(api):
    import pytest
    from sqlalchemy.exc import IntegrityError

    event, (p0, p1), _, (a, *_) = bidding(api)
    open_auction(api, event)
    assert bid(api, event, a, p0, MIN_BID).status_code == 200
    for stall_ in (p1, p0):
        with pytest.raises(IntegrityError), api.app.state.sessions.begin() as session:
            session.execute(
                text(
                    "insert into bid_leaders "
                    "(auction_id, stall_id, bid_id, vendor_id, amount_paise) "
                    "select auction_id, :stall, bid_id, vendor_id, amount_paise from bid_leaders"
                ),
                {"stall": stall_ if stall_ == p1 else str(uuid.uuid4())},
            )


def test_analytics_report_simulated_premium_money(api):
    event, _, _, (a, b, _) = bidding(api)
    assert api.http.get(url(event, "/analytics"), headers=bearer()).json()["premium"] is None
    reservation = won(api, event, a, b)
    mid = api.http.get(url(event, "/analytics"), headers=bearer()).json()["premium"]
    assert mid["bid_count"] == 2 and mid["reserved_paise"] == MIN_BID + STEP
    assert mid["confirmed_paise"] == 0
    api.http.post(
        url(event, f"/allocations/{reservation['id']}/confirm"),
        json={"accepted": True},
        headers=bearer(),
    )
    done = api.http.get(url(event, "/analytics"), headers=bearer()).json()["premium"]
    assert done["confirmed_paise"] == MIN_BID + STEP and done["reserved_paise"] == 0


def test_an_edit_that_would_break_a_lead_or_reservation_is_refused(api):
    event, (p0, _), _, (a, b, _) = bidding(api)
    open_auction(api, event)
    bid(api, event, a, p0, MIN_BID)
    path = url(event, f"/vendors/{a}")
    refused = api.http.patch(path, json={"required_width_m": 4.5}, headers=bearer())
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "LEAD_INVALIDATED"
    harmless = api.http.patch(path, json={"required_width_m": 2.5}, headers=bearer())
    assert harmless.status_code == 200
    move_deadline(api, "close_at", -5)
    close(api, event)  # a now holds a reservation, which is protected the same way
    again = api.http.patch(path, json={"requires_water": True}, headers=bearer())
    assert again.status_code == 409 and again.json()["error"]["code"] == "LEAD_INVALIDATED"
    cancel = api.http.post(
        url(event, "/auction/cancel"), json={"reason": "Reset"}, headers=bearer()
    )
    assert cancel.status_code == 200
    assert api.http.patch(path, json={"requires_water": True}, headers=bearer()).status_code == 200


def test_the_organiser_still_sees_a_standard_stall_shortage_after_opening(api):
    event, _, _, _ = bidding(api, premium=2, standard=0, vendors=3)
    open_auction(api, event)
    seen = api.http.get(url(event, "/auction"), headers=bearer()).json()
    assert seen["warnings"] == ["STANDARD_CAPACITY_SHORT"]


def test_auction_results_say_what_happened(api):
    event, (p0, _), _, (a, b, _) = bidding(api)
    won(api, event, a, b)
    (lost,) = messages(api, event, a, "AUCTION_RESULT")
    assert lost == "Bidding has closed. You did not win a premium stall."
    (winner,) = messages(api, event, b, "AUCTION_RESULT")
    mine = participant(api, event, "VENDOR", b)[0].get(url(event, "/auction")).json()
    code = next(s["code"] for s in mine["stalls"] if s["stall_id"] == p0)
    assert winner == f"You won stall {code} with {money(MIN_BID + STEP)}. Confirm it to keep it."

import uuid

from tests.conftest import bearer
from tests.integration.helpers import current, participant, url
from tests.integration.test_scheduling import allocated_event

HEADER = "name,category,contact_name,contact_phone,required_width_m,required_length_m,"
HEADER += "requires_electricity,requires_water,vehicle_type,eta_at,unload_min,setup_min,"
HEADER += "helpers_required,notes"
GOOD = [
    "Candle Corner,CRAFT,Asha,+91 98000 00001,3,3,yes,no,VAN,"
    "2026-12-24T01:40:00+00:00,20,30,1,Brings a table",
    'Sweet Shop,FOOD,,,4.5,4.5,no,yes,SMALL_TRUCK,,25,40,2,"Sells laddoo, barfi"',
    "Plain Name,GENERAL,,,,,,,,,,,,",
]


def csv_text(*rows, header=HEADER):
    return "\n".join([header, *rows]) + "\n"


def send(api, event, text, commit=False, key=None, headers=None, raw=None):
    headers = dict(headers or bearer())
    if commit:
        headers["Idempotency-Key"] = key or str(uuid.uuid4())
    body = raw if raw is not None else text.encode()
    return api.http.post(
        url(event, "/vendors/import"),
        files={"file": ("vendors.csv", body, "text/csv")},
        data={"commit": "true" if commit else "false"},
        headers=headers,
    )


def vendors(api, event):
    return api.http.get(url(event, "/vendors"), headers=bearer()).json()["items"]


def test_a_preview_reports_every_row_and_creates_nothing(api):
    event = api.event()
    reply = send(api, event, csv_text(*GOOD))
    assert reply.status_code == 200, reply.text
    report = reply.json()
    assert report["committed"] is False and report["row_count"] == 3
    assert report["valid_count"] == 3 and report["errors"] == []
    assert [r["name"] for r in report["rows"]] == ["Candle Corner", "Sweet Shop", "Plain Name"]
    assert vendors(api, event) == []


def test_a_commit_creates_the_vendors_once_and_bumps_the_revision_once(api):
    event = api.event()
    before = current(api, event)["planning_revision"]
    first = send(api, event, csv_text(*GOOD), commit=True, key="import-1")
    assert first.status_code == 200, first.text
    assert first.json()["committed"] is True and len(first.json()["created"]) == 3
    again = send(api, event, csv_text(*GOOD), commit=True, key="import-1")
    assert again.status_code == 200 and again.json() == first.json()
    rows = {v["name"]: v for v in vendors(api, event)}
    assert set(rows) == {"Candle Corner", "Sweet Shop", "Plain Name"}
    candle, sweet = rows["Candle Corner"], rows["Sweet Shop"]
    assert candle["status"] == "INVITED" and candle["requires_electricity"] is True
    assert candle["required_width_m"] == 3 and candle["helpers_required"] == 1
    assert candle["contact_phone"] == "+91 98000 00001" and candle["vehicle_type"] == "VAN"
    assert sweet["notes"] == "Sells laddoo, barfi" and sweet["eta_at"] is None
    assert rows["Plain Name"]["required_width_m"] is None
    assert current(api, event)["planning_revision"] == before + 1
    reused = send(api, event, csv_text(GOOD[0]), commit=True, key="import-1")
    assert reused.status_code == 409 and reused.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_a_commit_needs_an_idempotency_key(api):
    event = api.event()
    bare = api.http.post(
        url(event, "/vendors/import"),
        files={"file": ("v.csv", csv_text(*GOOD).encode(), "text/csv")},
        data={"commit": "true"},
        headers=bearer(),
    )
    assert bare.status_code == 422
    assert vendors(api, event) == []
    assert send(api, event, csv_text(*GOOD), commit=True).status_code == 200


def test_one_bad_row_blocks_the_whole_commit(api):
    event = api.event()
    bad = [
        GOOD[0],
        "Wide Stall,CRAFT,,,abc,3,,,,,,,,",
        "Wrong Vehicle,CRAFT,,,,,,,SPACESHIP,,,,,",
        "No Zone Time,CRAFT,,,,,,,,2026-12-24T01:40:00,,,,",
        ",FOOD,,,,,,,,,,,,",
        "Big Helpers,FOOD,,,,,,,,,,,99,",
    ]
    preview = send(api, event, csv_text(*bad)).json()
    assert preview["valid_count"] == 1
    by_row = {}
    for error in preview["errors"]:
        by_row.setdefault(error["row"], []).append(error["field"])
    assert by_row == {
        3: ["required_width_m"],
        4: ["vehicle_type"],
        5: ["eta_at"],
        6: ["name"],
        7: ["helpers_required"],
    }
    refused = send(api, event, csv_text(*bad), commit=True)
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "IMPORT_HAS_ERRORS"
    assert refused.json()["error"]["details"]["errors"]
    assert vendors(api, event) == []


def test_duplicate_names_are_caught_in_the_file_and_against_existing_vendors(api):
    event = api.event()
    send(api, event, csv_text(GOOD[0]), commit=True)
    rows = [GOOD[1], "sweet shop,FOOD,,,,,,,,,,,,", "CANDLE corner,CRAFT,,,,,,,,,,,,"]
    errors = send(api, event, csv_text(*rows)).json()["errors"]
    assert [(e["row"], e["code"]) for e in errors] == [(3, "DUPLICATE_NAME"), (4, "DUPLICATE_NAME")]


def test_text_that_starts_like_a_spreadsheet_formula_is_refused(api):
    event = api.event()
    rows = ['=HYPERLINK("http://example.test"),CRAFT,,,,,,,,,,,,', "Fine,CRAFT,@someone,,,,,,,,,,,"]
    errors = send(api, event, csv_text(*rows)).json()["errors"]
    assert [(e["row"], e["field"], e["code"]) for e in errors] == [
        (2, "name", "FORMULA_NOT_ALLOWED"),
        (3, "contact_name", "FORMULA_NOT_ALLOWED"),
    ]


def test_the_file_itself_is_checked(api):
    event = api.event()

    def code(reply, status=422):
        assert reply.status_code == status, reply.text
        return reply.json()["error"]["code"]

    assert code(send(api, event, "", raw=b"")) == "INVALID_FILE"
    assert code(send(api, event, "", raw=b"\xff\xfe\x00bad")) == "INVALID_FILE"
    assert code(send(api, event, csv_text(GOOD[0], header="name,colour"))) == "INVALID_FILE"
    assert code(send(api, event, csv_text(GOOD[0], header="name,notes"))) == "INVALID_FILE"
    assert code(send(api, event, HEADER + "\n")) == "INVALID_FILE"  # no rows
    many = csv_text(*[f"V{n},CRAFT,,,,,,,,,,,," for n in range(501)])
    assert code(send(api, event, many)) == "INVALID_FILE"
    huge = csv_text(f"Big,CRAFT,,,,,,,,,,,,{'x' * 300_000}")
    assert code(send(api, event, huge), 413) == "FILE_TOO_LARGE"
    short = send(api, event, csv_text("Short,CRAFT"))
    assert short.status_code == 200 and short.json()["valid_count"] == 1
    long_row = send(api, event, csv_text(GOOD[0] + ",extra"))
    assert long_row.json()["errors"][0]["code"] == "TOO_MANY_VALUES"
    bom = send(api, event, "", raw=b"\xef\xbb\xbf" + csv_text(GOOD[2]).encode())
    assert bom.status_code == 200 and bom.json()["valid_count"] == 1


def test_who_may_import_and_when(api):
    event = api.event()
    vendor_id = api.subject(event["id"], "VENDOR")
    client, headers = participant(api, event, "VENDOR", vendor_id)
    forbidden = client.post(
        url(event, "/vendors/import"),
        files={"file": ("v.csv", csv_text(GOOD[2]).encode(), "text/csv")},
        data={"commit": "false"},
        headers=headers,
    )
    assert forbidden.status_code == 403
    other = send(api, event, csv_text(GOOD[2]), headers=bearer("bob"))
    assert other.status_code == 404
    unauth = api.http.post(
        url(event, "/vendors/import"),
        files={"file": ("v.csv", b"x", "text/csv")},
        data={"commit": "false"},
    )
    assert unauth.status_code == 401
    draft = api.event(stage="DRAFT")
    assert send(api, draft, csv_text(GOOD[2]), commit=True).status_code == 200
    final, _, _ = allocated_event(api)
    late = send(api, final, csv_text(GOOD[2]), commit=True)
    assert late.status_code == 409 and late.json()["error"]["code"] == "INVALID_TRANSITION"
    assert send(api, final, csv_text(GOOD[2])).status_code == 409  # a preview is refused too


def test_the_template_file_matches_what_the_import_accepts(api):
    event = api.event()
    reply = api.http.get(url(event, "/vendors/import/template"), headers=bearer())
    assert reply.status_code == 200 and reply.headers["content-type"].startswith("text/csv")
    assert reply.text.splitlines()[0] == HEADER
    sample = send(
        api, event, reply.text.replace("\n", "\nTemplate Vendor,", 1).splitlines()[0] + "\n"
    )
    assert sample.status_code == 422  # a header with no rows is not a file to import
    assert "attachment" in reply.headers["content-disposition"]


def test_a_reused_key_on_another_event_still_imports_there(api):
    def commit(event):
        return api.http.post(
            url(event, "/vendors/import"),
            files={"file": ("v.csv", b"name,category\nCandle Corner,CRAFT\n", "text/csv")},
            data={"commit": "true"},
            headers={**bearer(), "Idempotency-Key": "same-key"},
        )

    first, second = api.event(), api.event()
    one, two = commit(first), commit(second)
    assert one.status_code == two.status_code == 200, two.text
    assert one.json()["created"] != two.json()["created"]
    listed = api.http.get(url(second, "/vendors"), headers=bearer()).json()["items"]
    assert [v["name"] for v in listed] == ["Candle Corner"]
    assert commit(second).json() == two.json()  # still replays within one event

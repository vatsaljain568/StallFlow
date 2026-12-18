"""Vendor CSV import: parse and check a file. No database access, so it is easy to test.

The caller decides what to do with the report: show it (preview) or create the vendors
(commit, all or nothing).
"""

import csv
import io

from pydantic import ValidationError

from app.core.errors import ApiError
from app.modules.participants.schemas import VendorCreate

COLUMNS = (
    "name",
    "category",
    "contact_name",
    "contact_phone",
    "required_width_m",
    "required_length_m",
    "requires_electricity",
    "requires_water",
    "vehicle_type",
    "eta_at",
    "unload_min",
    "setup_min",
    "helpers_required",
    "notes",
)
REQUIRED = ("name", "category")
MAX_BYTES = 256 * 1024
MAX_ROWS = 500
# A spreadsheet would run text that starts with these as a formula. Phone numbers may
# legitimately start with "+", so that column is exempt.
TEXT_COLUMNS = ("name", "category", "contact_name", "notes")
FORMULA_START = ("=", "+", "@", "\t", "\r")
SAMPLE = (
    "Example Vendor,CRAFT,Asha,+91 98000 00000,3,3,yes,no,VAN,2026-12-24T01:40:00+00:00,"
    "20,30,1,Delete this example row"
)


def template() -> str:
    return ",".join(COLUMNS) + "\n" + SAMPLE + "\n"


def invalid(message: str, **details) -> ApiError:
    return ApiError(422, "INVALID_FILE", message, details)


def read_rows(raw: bytes) -> list[tuple[int, list[str]]]:
    """Decode the file and return (row number, cells). Row 1 is the header."""
    if len(raw) > MAX_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE", f"The file may be at most {MAX_BYTES // 1024} KiB.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise invalid("The file must be UTF-8 text.") from None
    try:
        records = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as error:
        raise invalid(f"The file is not valid CSV: {error}") from None
    numbered = [
        (n, cells) for n, cells in enumerate(records, start=1) if any(c.strip() for c in cells)
    ]
    if not numbered or numbered[0][0] != 1:
        raise invalid("The first row must be the column names.")
    return numbered


def header_of(cells: list[str]) -> list[str]:
    names = [cell.strip().lower() for cell in cells]
    if len(set(names)) != len(names):
        raise invalid("A column name is repeated.")
    unknown = [name for name in names if name not in COLUMNS]
    if unknown:
        raise invalid("Unknown column(s).", unknown_columns=unknown, allowed_columns=list(COLUMNS))
    missing = [name for name in REQUIRED if name not in names]
    if missing:
        raise invalid("Required column(s) are missing.", missing_columns=missing)
    return names


def problem(row: int, field: str | None, code: str, message: str) -> dict:
    return {"row": row, "field": field, "code": code, "message": message}


def check_row(row: int, header: list[str], cells: list[str]) -> tuple[dict | None, list[dict]]:
    if len(cells) > len(header):
        return None, [
            problem(row, None, "TOO_MANY_VALUES", "This row has more values than columns.")
        ]
    values = {name: cell.strip() for name, cell in zip(header, cells, strict=False) if cell.strip()}
    found = []
    for field in TEXT_COLUMNS:
        text = values.get(field, "")
        if text.startswith(FORMULA_START):
            found.append(
                problem(
                    row, field, "FORMULA_NOT_ALLOWED", "Text may not start with = + @ or a tab."
                )
            )
    if found:
        return None, found
    try:
        return VendorCreate.model_validate(values), []
    except ValidationError as error:
        for item in error.errors():
            field = str(item["loc"][0]) if item["loc"] else None
            code = "REQUIRED" if item["type"] == "missing" else "INVALID_VALUE"
            found.append(problem(row, field, code, item["msg"]))
        return None, found


def check_file(raw: bytes, existing_names: set[str]) -> dict:
    """Return the report: rows, errors and the parsed vendors for the rows that are fine."""
    numbered = read_rows(raw)
    header = header_of(numbered[0][1])
    body = numbered[1:]
    if not body:
        raise invalid("The file has no vendor rows.")
    if len(body) > MAX_ROWS:
        raise invalid(f"At most {MAX_ROWS} vendors can be imported at once.")
    seen = {name.casefold() for name in existing_names}
    rows, errors, vendors = [], [], []
    for row, cells in body:
        vendor, found = check_row(row, header, cells)
        label = dict(zip(header, (c.strip() for c in cells), strict=False)).get("name", "")
        key = label.casefold()
        if label and key in seen:
            found.append(
                problem(row, "name", "DUPLICATE_NAME", "A vendor with this name already exists.")
            )
        seen.add(key)
        errors.extend(found)
        if not found:
            vendors.append(vendor)
        rows.append(
            {
                "row": row,
                "name": label,
                "category": dict(zip(header, (c.strip() for c in cells), strict=False)).get(
                    "category", ""
                ),
                "status": "ERROR" if found else "OK",
            }
        )
    return {
        "row_count": len(body),
        "valid_count": len(vendors),
        "rows": rows,
        "errors": errors,
        "vendors": vendors,
    }

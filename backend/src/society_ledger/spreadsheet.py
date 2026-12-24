"""Zero-dependency Excel (.xlsx) and CSV reader/writer for member import & ledger export."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _col_letters(index_zero_based: int) -> str:
    n = index_zero_based + 1
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _col_index_from_ref(ref: str) -> int:
    match = re.match(r"([A-Za-z]+)", ref or "")
    if not match:
        return 0
    idx = 0
    for ch in match.group(1).upper():
        idx = idx * 26 + (ord(ch) - 64)
    return max(0, idx - 1)


def _xml_cell(cell_ref: str, value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return f'<c r="{cell_ref}" t="b"><v>{1 if value else 0}</v></c>'
    if isinstance(value, (int, float)):
        return f'<c r="{cell_ref}"><v>{value}</v></c>'
    text = xml_escape(str(value))
    return f'<c r="{cell_ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def build_xlsx_bytes(headers: list[str], rows: list[list[Any]], sheet_name: str = "Sheet1") -> bytes:
    """Create a minimal valid OpenXML .xlsx workbook using only Python stdlib."""
    safe_sheet = re.sub(r'[\[\]:*?/\\]', " ", sheet_name).strip()[:31] or "Sheet1"
    sheet_rows: list[str] = []
    all_rows = [headers] + rows
    for r_idx, row in enumerate(all_rows, start=1):
        cells = "".join(
            _xml_cell(f"{_col_letters(c_idx)}{r_idx}", val)
            for c_idx, val in enumerate(row)
        )
        sheet_rows.append(f'<row r="{r_idx}">{cells}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData>'
        '</worksheet>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{xml_escape(safe_sheet)}" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _read_xlsx_rows(raw_bytes: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        names = set(zf.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("main:si", _NS):
                text = "".join((t.text or "") for t in si.findall(".//main:t", _NS))
                shared.append(text)

        sheet_path = "xl/worksheets/sheet1.xml"
        if sheet_path not in names:
            candidates = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not candidates:
                raise ValueError("No worksheet found inside Excel file.")
            sheet_path = candidates[0]

        ws_root = ET.fromstring(zf.read(sheet_path))
        rows: list[list[str]] = []
        for row_el in ws_root.findall(".//main:sheetData/main:row", _NS):
            cells: dict[int, str] = {}
            max_col = -1
            for c_el in row_el.findall("main:c", _NS):
                col = _col_index_from_ref(c_el.attrib.get("r", ""))
                max_col = max(max_col, col)
                ctype = c_el.attrib.get("t", "")
                val = ""
                if ctype == "s":
                    v_el = c_el.find("main:v", _NS)
                    if v_el is not None and (v_el.text or "").isdigit():
                        idx = int(v_el.text)
                        if 0 <= idx < len(shared):
                            val = shared[idx]
                elif ctype == "inlineStr":
                    val = "".join((t.text or "") for t in c_el.findall(".//main:t", _NS))
                else:
                    v_el = c_el.find("main:v", _NS)
                    val = (v_el.text or "") if v_el is not None else ""
                cells[col] = val.strip()
            if max_col >= 0:
                rows.append([cells.get(i, "") for i in range(max_col + 1)])
        return rows


def _read_csv_rows(raw_bytes: bytes) -> list[list[str]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    return [[cell.strip() for cell in row] for row in reader if any(cell.strip() for cell in row)]


def _normalize_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def parse_members_spreadsheet(filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """Parse an uploaded .xlsx or .csv file into a preview list of society members."""
    lower = (filename or "").lower()
    if lower.endswith(".xlsx"):
        try:
            rows = _read_xlsx_rows(raw_bytes)
        except Exception as exc:
            raise ValueError(f"Could not read .xlsx file: {exc}") from exc
    elif lower.endswith(".csv"):
        rows = _read_csv_rows(raw_bytes)
    else:
        raise ValueError("Unsupported file format. Please upload an .xlsx or .csv file.")

    if not rows:
        return {"headers": [], "members": [], "warnings": ["File is empty."]}

    first_norm = [_normalize_header(c) for c in rows[0]]
    name_aliases = {"name", "member", "membername", "fullname", "names"}
    phone_aliases = {"phone", "mobile", "mobilenumber", "contact", "phonenumber", "whatsapp", "tel"}
    sr_aliases = {"sr", "srno", "no", "sno", "id", "index"}

    name_col = next((i for i, h in enumerate(first_norm) if h in name_aliases), None)
    phone_col = next((i for i, h in enumerate(first_norm) if h in phone_aliases), None)
    sr_col = next((i for i, h in enumerate(first_norm) if h in sr_aliases), None)

    warnings: list[str] = []
    if name_col is not None:
        headers = rows[0]
        data_rows = rows[1:]
    else:
        # No recognized header row — treat column 0 as Name, column 1 as Phone
        headers = []
        data_rows = rows
        name_col = 0
        phone_col = 1 if len(rows[0]) > 1 else None
        if sr_col is None and len(rows[0]) >= 2 and rows[0][0].isdigit():
            name_col = 1
            phone_col = 2 if len(rows[0]) > 2 else None
        warnings.append("No standard header detected — imported column positions as Name / Phone.")

    members: list[dict[str, str]] = []
    for row in data_rows:
        if any(cell.strip().upper() in ("TOTAL", "GRAND TOTAL") for cell in row[:2]):
            break
        if name_col >= len(row):
            continue
        name = row[name_col].strip()
        if not name or re.fullmatch(r"[\d,.\-+]+", name):
            continue
        raw_phone = row[phone_col].strip() if phone_col is not None and phone_col < len(row) else ""
        # Strip trailing .0 that Excel sometimes writes for numeric phone cells
        if re.fullmatch(r"\d+\.0+", raw_phone):
            raw_phone = raw_phone.split(".", 1)[0]
        members.append({"name": name, "phone": raw_phone})

    return {"headers": headers, "members": members, "warnings": warnings}


def build_month_xlsx(sheet: dict[str, Any]) -> bytes:
    month = sheet["month"]
    headers = [
        "Sr No", "Member Name", "Phone", "Share", "Loan Amount", "Opening Balance",
        "Repaid Amount", "Balance Loan", "Interest", "Fine", "Total Payable",
        "Paid Amount", "Total Share", "Status", "Payment Method", "Payment Date", "Remark",
    ]
    rows = [
        [
            e["sr_no"], e["name"], e.get("phone", ""), e["share"],
            e["original_loan_amount"], e["opening_loan_balance"], e["repaid_amount"],
            e["closing_loan_balance"], e["interest"], e["fine"], e["total_payable"],
            e["paid_amount"], e["total_share"], e["paid_status"],
            e.get("payment_method", ""), e.get("payment_date", ""), e.get("remark", ""),
        ]
        for e in sheet["entries"]
    ]
    s = sheet["summary"]
    rows.append([])
    rows.append(["TOTAL", "", "", s["total_share_collected"], "", "", s["total_repaid"],
                 s["total_outstanding_loans"], s["total_interest"], s["total_fine"],
                 s["total_due"], s["total_collected"], "", "", "", "", ""])
    rows.append(["Opening Cash", s["opening_cash"]])
    rows.append(["Extra Adjustment", s["extra_adjustment"]])
    rows.append(["Total Available", s["total_available"]])
    rows.append(["Loans Disbursed", s["loans_disbursed"]])
    rows.append(["Closing Cash", s["closing_cash"]])
    return build_xlsx_bytes(headers, rows, sheet_name=f"{month['year']}-{month['month']:02d}")


def build_all_xlsx(db: Any, month_names: list[str]) -> bytes:
    headers = [
        "Year", "Month", "Month Status", "Sr No", "Member Name", "Phone", "Share",
        "Loan Amount", "Opening Balance", "Repaid Amount", "Balance Loan",
        "Interest", "Fine", "Total Payable", "Paid Amount", "Total Share",
        "Status", "Payment Method", "Payment Date", "Remark",
    ]
    rows: list[list[Any]] = []
    for m in sorted(db.list_months(), key=lambda x: (x["year"], x["month"])):
        sheet = db.get_month_sheet(m["id"])
        if not sheet:
            continue
        for e in sheet["entries"]:
            rows.append([
                m["year"], month_names[m["month"]], m["status"],
                e["sr_no"], e["name"], e.get("phone", ""), e["share"],
                e["original_loan_amount"], e["opening_loan_balance"], e["repaid_amount"],
                e["closing_loan_balance"], e["interest"], e["fine"], e["total_payable"],
                e["paid_amount"], e["total_share"], e["paid_status"],
                e.get("payment_method", ""), e.get("payment_date", ""), e.get("remark", ""),
            ])
    return build_xlsx_bytes(headers, rows, sheet_name="All Months")

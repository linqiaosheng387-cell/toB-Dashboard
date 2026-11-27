"""Excel (.xlsx) export for the employee module.

Builds a self-contained workbook with up to two sheets:
  1. summary - report scope (company / month / keyword) and the five metrics
  2. detail  - every matching employee, one row each, with freeze panes and an
               auto-filter so finance can re-sort, sum and reconcile

Both sheets reuse the read-side helpers (``employee_query_service`` and
``metrics_service``), so row-level company isolation, the keyword and the
month window are enforced exactly the same way as the list/metrics endpoints.
Amounts stay real numbers with Excel currency formats rather than text, so the
workbook stays usable for calculations.
"""
from datetime import datetime
from io import BytesIO
from urllib.parse import quote

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from employee.models.gac_tables import company_info
from employee.services import (
    employee_query_service,
    metrics_service,
    threshold_service,
)

# Brand palette, mirrored from the web UI and the order export.
NAVY = "1F3A56"
BLUE = "2F76B2"
BAND = "F6F9FC"
BORDER_COLOR = "D6DEE8"

FONT_NAME = "Microsoft YaHei"
CURRENCY_FMT = '"₦"#,##0.00'
INT_FMT = "#,##0"


def _column_specs(lang: str) -> list[dict]:
    """The seven selectable detail columns (the action column is not exported)."""
    labels = {
        "zh": {
            "id": "员工ID", "name": "姓名", "phone": "手机号",
            "corp": "企业钱包余额", "rechargeThreshold": "充值阈值",
            "spend": "当月用车支出", "income": "当月被充值",
        },
        "en": {
            "id": "Employee ID", "name": "Name", "phone": "Phone",
            "corp": "Wallet balance", "rechargeThreshold": "Recharge threshold",
            "spend": "Monthly ride spend", "income": "Monthly recharge",
        },
    }[lang]
    return [
        {"key": "id", "header": labels["id"], "width": 12, "kind": "text"},
        {"key": "name", "header": labels["name"], "width": 14, "kind": "text"},
        {"key": "phone", "header": labels["phone"], "width": 16, "kind": "text"},
        {"key": "corp", "header": labels["corp"], "width": 18, "kind": "currency"},
        {"key": "rechargeThreshold", "header": labels["rechargeThreshold"],
         "width": 16, "kind": "threshold"},
        {"key": "spend", "header": labels["spend"], "width": 18, "kind": "currency"},
        {"key": "income", "header": labels["income"], "width": 18, "kind": "currency"},
    ]


def resolve_columns(selected: list[str], lang: str) -> list[dict]:
    """Order and validate the requested column keys against the known specs."""
    specs = {spec["key"]: spec for spec in _column_specs(lang)}
    if not selected:
        return list(specs.values())
    ordered = [specs[key] for key in selected if key in specs]
    return ordered or list(specs.values())


def _thin_border() -> Border:
    side = Side(style="thin", color=BORDER_COLOR)
    return Border(left=side, right=side, top=side, bottom=side)


def _company_scope_text(
    gac_db: Session, company_scope: int | None, lang: str
) -> str:
    """Human-readable company scope; None means every company (admin)."""
    if company_scope is None:
        return "全部公司" if lang == "zh" else "All companies"
    name = gac_db.execute(
        select(company_info.c.company_name).where(
            company_info.c.company_id == company_scope
        )
    ).scalar_one_or_none()
    return name or f"#{company_scope}"


def _fetch_rows(
    gac_db: Session,
    mgmt_db: Session,
    company_scope: int | None,
    keyword: str,
    month_begin,
    month_end,
) -> list[dict]:
    """All matching employees (no pagination) with the resolved threshold."""
    base = employee_query_service._build_base(
        company_scope, keyword, month_begin, month_end
    )
    records = gac_db.execute(
        base.order_by(employee_query_service.user_company.c.user_id)
    ).mappings().all()

    user_ids = [int(r["user_id"]) for r in records]
    threshold_map = threshold_service.load_threshold_map(mgmt_db, user_ids)

    rows = []
    for r in records:
        uid = int(r["user_id"])
        rows.append(
            {
                "id": str(uid),
                "name": r["user_name"],
                "phone": r["phone"],
                "corp": r["wallet_balance"],
                "rechargeThreshold": threshold_service.resolve_threshold(
                    int(r["company_id"]), uid, threshold_map.get(uid)
                ),
                "spend": r["month_spend"],
                "income": r["month_recharge"],
            }
        )
    return rows


def _cell_value(row: dict, key: str):
    """Native Python value; number formatting is applied by the caller."""
    value = row[key]
    if value is None:
        return "—"
    if key in ("corp", "spend", "income", "rechargeThreshold"):
        return float(value)
    return value


def _build_summary_sheet(
    ws,
    *,
    gac_db: Session,
    company_scope: int | None,
    keyword: str,
    month_begin,
    month_end,
    month_label: str,
    lang: str,
) -> None:
    ws.sheet_view.showGridLines = False
    thin = _thin_border()
    navy_font = Font(name=FONT_NAME, color=NAVY, bold=True, size=14)
    section_font = Font(name=FONT_NAME, color=NAVY, bold=True, size=11)
    label_font = Font(name=FONT_NAME, color="475569", size=10)
    header_fill = PatternFill("solid", fgColor=BLUE)
    header_font = Font(name=FONT_NAME, color="FFFFFF", bold=True, size=10)

    ws.merge_cells("A1:D1")
    ws["A1"] = "员工数据导出报告" if lang == "zh" else "Employee Export Report"
    ws["A1"].font = navy_font

    scope = _company_scope_text(gac_db, company_scope, lang)
    info = [
        ("公司范围" if lang == "zh" else "Company", scope),
        ("统计月份" if lang == "zh" else "Month", month_label),
        ("生成时间" if lang == "zh" else "Generated at",
         datetime.now().strftime("%Y-%m-%d %H:%M")),
    ]
    if keyword:
        info.append(("关键词" if lang == "zh" else "Keyword", keyword))

    row_idx = 3
    for label, value in info:
        ws.cell(row_idx, 1, label).font = label_font
        ws.merge_cells(start_row=row_idx, start_column=2,
                       end_row=row_idx, end_column=4)
        ws.cell(row_idx, 2, value).font = Font(
            name=FONT_NAME, size=10, color="111827"
        )
        row_idx += 1

    # Key metrics table.
    row_idx += 1
    ws.cell(row_idx, 1, "核心指标" if lang == "zh" else "Key metrics").font = (
        section_font
    )
    row_idx += 1
    metric_header = ["指标", "数值"] if lang == "zh" else ["Metric", "Value"]
    for col, text in enumerate(metric_header, start=1):
        cell = ws.cell(row_idx, col, text)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = thin
        cell.alignment = Alignment(horizontal="center")
    row_idx += 1

    metrics = metrics_service.compute_metrics(
        gac_db, company_scope, month_begin, month_end
    )
    metric_rows = [
        ("员工总数" if lang == "zh" else "Total employees",
         metrics["employee_count"], INT_FMT),
        ("员工企业钱包总额" if lang == "zh" else "Wallet total",
         float(metrics["wallet_total"]), CURRENCY_FMT),
        ("打车员工数" if lang == "zh" else "Employees with rides",
         metrics["taxi_employee_count"], INT_FMT),
        ("用车支出金额" if lang == "zh" else "Ride spend",
         float(metrics["ride_amount"]), CURRENCY_FMT),
        ("员工被充值金额" if lang == "zh" else "Recharge amount",
         float(metrics["recharge_amount"]), CURRENCY_FMT),
    ]
    for i, (label, value, fmt) in enumerate(metric_rows):
        label_cell = ws.cell(row_idx, 1, label)
        value_cell = ws.cell(row_idx, 2, value)
        label_cell.font = Font(name=FONT_NAME, size=10, color="334155")
        value_cell.font = Font(name=FONT_NAME, size=10, bold=True, color=NAVY)
        value_cell.number_format = fmt
        value_cell.alignment = Alignment(horizontal="right")
        fill = PatternFill("solid", fgColor=BAND) if i % 2 else None
        for col in (1, 2):
            c = ws.cell(row_idx, col)
            c.border = thin
            if fill:
                c.fill = fill
        row_idx += 1

    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 12


def _build_detail_sheet(ws, *, rows: list[dict], columns: list[dict]) -> int:
    thin = _thin_border()
    header_fill = PatternFill("solid", fgColor=BLUE)
    header_font = Font(name=FONT_NAME, color="FFFFFF", bold=True, size=10)

    for col, spec in enumerate(columns, start=1):
        cell = ws.cell(1, col, spec["header"])
        cell.fill = header_fill
        cell.font = header_font
        cell.border = thin
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = spec["width"]
    ws.row_dimensions[1].height = 22

    for count, row in enumerate(rows):
        excel_row = count + 2
        for col, spec in enumerate(columns, start=1):
            value = _cell_value(row, spec["key"])
            cell = ws.cell(excel_row, col, value)
            cell.font = Font(name=FONT_NAME, size=10, color="334155")
            cell.border = thin
            if spec["kind"] in ("currency", "threshold") and isinstance(
                value, float
            ):
                cell.number_format = CURRENCY_FMT
                cell.alignment = Alignment(horizontal="right")
            if count % 2 == 1:
                cell.fill = PatternFill("solid", fgColor=BAND)

    last_row = len(rows) + 1
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{last_row}"
    return len(rows)


def build_workbook(
    gac_db: Session,
    mgmt_db: Session,
    company_scope: int | None,
    keyword: str,
    month: str | None,
    columns: list[str],
    lang: str,
    include_summary: bool,
    include_detail: bool,
) -> bytes:
    """Return the .xlsx file as bytes for the given filtered scope."""
    from employee.services import time_windows

    month_begin, month_end = time_windows.month_window(month)
    month_label = month or month_begin.strftime("%Y-%m")

    wb = Workbook()
    wb.remove(wb.active)

    if include_summary:
        ws = wb.create_sheet("汇总指标" if lang == "zh" else "Summary")
        _build_summary_sheet(
            ws,
            gac_db=gac_db,
            company_scope=company_scope,
            keyword=keyword,
            month_begin=month_begin,
            month_end=month_end,
            month_label=month_label,
            lang=lang,
        )

    if include_detail:
        ws = wb.create_sheet("员工明细" if lang == "zh" else "Detail")
        rows = _fetch_rows(
            gac_db, mgmt_db, company_scope, keyword, month_begin, month_end
        )
        selected = resolve_columns(columns, lang)
        _build_detail_sheet(ws, rows=rows, columns=selected)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_filename(lang: str) -> str:
    """Default, safe filename (the route URL-encodes it for the header)."""
    stamp = datetime.now().strftime("%Y%m%d")
    base = "员工明细" if lang == "zh" else "EmployeeExport"
    return f"{base}_{stamp}.xlsx"


def encode_content_disposition(filename: str) -> str:
    """Build a Content-Disposition header that survives non-ASCII names."""
    return (
        'attachment; filename="export.xlsx"; '
        f"filename*=UTF-8''{quote(filename)}"
    )

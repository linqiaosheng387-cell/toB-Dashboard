"""Excel (.xlsx) export for enterprise recharge records.

Builds a self-contained workbook with up to two sheets:
  1. summary - report scope, headline metrics and a status/result breakdown
  2. detail  - every matching recharge row, one row per record, with freeze
               panes and auto-filter so finance can re-sort, sum and reconcile

The filtered statement reuses the read-side helpers, so row-level company
isolation and every list/metrics filter are enforced exactly the same way.
Status/result codes are turned into localized labels (the frontend passes the
language), while amounts stay real numbers with Excel number formats rather
than text, so the workbook stays usable for calculations.
"""
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from urllib.parse import quote

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from recharge.models.recharge import RechargeRecord
from recharge.services import query_service

# Brand palette, mirrored from the web UI.
NAVY = "1F3A56"
BLUE = "2F76B2"
LIGHT = "EAF2F9"
BAND = "F6F9FC"
BORDER = "D6DEE8"

FONT_NAME = "Microsoft YaHei"
CURRENCY_FMT = '"₦"#,##0.00'
DATE_FMT = "yyyy-mm-dd hh:mm"

# Localized labels for the stored status/result codes.
STATUS_LABELS: dict[str, dict[str, str]] = {
    "zh": {"COMPLETED": "已完成"},
    "en": {"COMPLETED": "Completed"},
}

# Human-readable labels for the quick time presets.
PRESET_LABELS: dict[str, dict[str, str]] = {
    "zh": {
        "today": "今天", "yesterday": "昨天", "last_3_days": "过去三天",
        "last_week": "过去一周", "last_month": "过去一个月", "all": "总体",
    },
    "en": {
        "today": "Today", "yesterday": "Yesterday", "last_3_days": "Last 3 days",
        "last_week": "Last week", "last_month": "Last month", "all": "All time",
    },
}


def _column_specs(lang: str) -> list[dict]:
    """Each spec describes one selectable detail column."""
    labels = {
        "zh": {
            "rechargeId": "充值ID", "id": "用户ID", "phone": "手机号码",
            "amount": "充值金额", "walletAfter": "充值后钱包金额",
            "time": "充值时间", "status": "充值状态", "result": "处理结果",
        },
        "en": {
            "rechargeId": "Recharge ID", "id": "User ID", "phone": "Phone number",
            "amount": "Recharge amount", "walletAfter": "Balance after recharge",
            "time": "Recharge time", "status": "Recharge status", "result": "Result",
        },
    }[lang]
    return [
        {"key": "rechargeId", "header": labels["rechargeId"], "width": 14, "kind": "text"},
        {"key": "id", "header": labels["id"], "width": 14, "kind": "text"},
        {"key": "phone", "header": labels["phone"], "width": 16, "kind": "text"},
        {"key": "amount", "header": labels["amount"], "width": 16, "kind": "currency"},
        {"key": "walletAfter", "header": labels["walletAfter"], "width": 20, "kind": "currency"},
        {"key": "time", "header": labels["time"], "width": 18, "kind": "date"},
        {"key": "status", "header": labels["status"], "width": 13, "kind": "text"},
        {"key": "result", "header": labels["result"], "width": 13, "kind": "text"},
    ]


def resolve_columns(selected: list[str], lang: str) -> list[dict]:
    """Order and validate the requested column keys against the known specs."""
    specs = {spec["key"]: spec for spec in _column_specs(lang)}
    if not selected:
        return list(specs.values())
    ordered = [specs[key] for key in selected if key in specs]
    return ordered or list(specs.values())


def _build_base(
    db: Session,
    account: str,
    *,
    preset: str,
    mode: str,
    start_date: datetime | None,
    end_date: datetime | None,
    status: str,
    keyword: str,
    company_id: int | None,
):
    """Resolve scope and build the shared filtered statement (no pagination)."""
    company_scope = query_service.resolve_company_scope(db, account)
    effective_scope = query_service.resolve_effective_scope(company_scope, company_id)
    start, end = query_service.resolve_time_window(preset, mode, start_date, end_date)
    stmt = query_service._apply_filters(
        select(RechargeRecord),
        effective_scope,
        start,
        end,
        status,
        keyword,
    )
    return stmt.order_by(RechargeRecord.create_time.desc(), RechargeRecord.id.desc())


def _status_label(code: str, lang: str) -> str:
    return STATUS_LABELS[lang].get(code, code)


def _cell_value(row: RechargeRecord, key: str, lang: str):
    """Extract a native Python value; number/date formatting is applied later."""
    if key == "rechargeId":
        return row.recharge_id
    if key == "id":
        return row.employee_id if row.employee_id is not None else "—"
    if key == "phone":
        return row.phone
    if key == "amount":
        return float(row.actual_amount)
    if key == "walletAfter":
        return float(row.balance_after)
    if key == "time":
        return row.create_time
    if key == "status":
        return _status_label(row.rpa_status, lang)
    return _status_label(row.result_label, lang)


def _scope_text(
    *,
    preset: str,
    mode: str,
    start_date: datetime | None,
    end_date: datetime | None,
    lang: str,
) -> str:
    """One human-readable line describing the time window used."""
    if mode == "detailed" and start_date is not None:
        start = start_date.strftime("%Y-%m-%d")
        end = end_date.strftime("%Y-%m-%d") if end_date is not None else start
        return f"{start} ~ {end}"
    return PRESET_LABELS[lang].get(preset, preset)


def _summary_numbers(db: Session, base) -> dict:
    """Headline metrics over the filtered scope via a single aggregate query."""
    sub = base.subquery()
    row = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(sub.c.actual_amount), Decimal("0")),
            func.coalesce(func.avg(sub.c.actual_amount), Decimal("0")),
            func.coalesce(func.max(sub.c.actual_amount), Decimal("0")),
            func.coalesce(func.min(sub.c.actual_amount), Decimal("0")),
            func.count(func.distinct(sub.c.employee_id)),
        )
    ).one()
    return {
        "record_count": row[0],
        "total_amount": float(row[1]),
        "avg_amount": float(row[2]),
        "max_amount": float(row[3]),
        "min_amount": float(row[4]),
        "employee_count": row[5],
    }


def _code_breakdown(db: Session, base, lang: str) -> list[tuple]:
    """Count records grouped by status/result, localized for the workbook."""
    sub = base.subquery()
    groups = db.execute(
        select(sub.c.rpa_status, sub.c.result_label, func.count())
        .group_by(sub.c.rpa_status, sub.c.result_label)
    ).all()
    status_buckets: dict[str, int] = {}
    result_buckets: dict[str, int] = {}
    for rpa_status, result_label, count in groups:
        status_buckets[rpa_status] = status_buckets.get(rpa_status, 0) + count
        result_buckets[result_label] = result_buckets.get(result_label, 0) + count

    entries: list[tuple] = []
    status_name = "充值状态" if lang == "zh" else "Recharge status"
    result_name = "处理结果" if lang == "zh" else "Result"
    for code, count in sorted(status_buckets.items()):
        entries.append((status_name, _status_label(code, lang), count))
    for code, count in sorted(result_buckets.items()):
        entries.append((result_name, _status_label(code, lang), count))
    return entries


def _thin_border() -> Border:
    side = Side(style="thin", color=BORDER)
    return Border(left=side, right=side, top=side, bottom=side)


def _build_summary_sheet(ws, *, db: Session, base, lang: str, scope: str,
                        status: str, keyword: str, last_sync: datetime | None) -> None:
    ws.sheet_view.showGridLines = False
    thin = _thin_border()
    navy_font = Font(name=FONT_NAME, color=NAVY, bold=True, size=14)
    section_font = Font(name=FONT_NAME, color=NAVY, bold=True, size=11)
    label_font = Font(name=FONT_NAME, color="475569", size=10)
    header_fill = PatternFill("solid", fgColor=BLUE)
    header_font = Font(name=FONT_NAME, color="FFFFFF", bold=True, size=10)

    # Title block.
    ws.merge_cells("A1:D1")
    ws["A1"] = "充值数据导出报告" if lang == "zh" else "Recharge Export Report"
    ws["A1"].font = navy_font

    info = [
        ("导出范围" if lang == "zh" else "Scope", scope),
        ("生成时间" if lang == "zh" else "Generated at",
         datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("数据更新于" if lang == "zh" else "Data updated at",
         last_sync.strftime("%Y-%m-%d %H:%M") if last_sync else "—"),
    ]
    row_idx = 3
    for label, value in info:
        ws.cell(row_idx, 1, label).font = label_font
        ws.merge_cells(start_row=row_idx, start_column=2, end_row=row_idx, end_column=4)
        ws.cell(row_idx, 2, value).font = Font(name=FONT_NAME, size=10, color="111827")
        row_idx += 1
    if keyword:
        ws.cell(row_idx, 1, "关键词" if lang == "zh" else "Keyword").font = label_font
        ws.merge_cells(start_row=row_idx, start_column=2, end_row=row_idx, end_column=4)
        ws.cell(row_idx, 2, keyword).font = Font(name=FONT_NAME, size=10)
        row_idx += 1

    # Headline metrics table.
    row_idx += 1
    ws.cell(row_idx, 1, "核心指标" if lang == "zh" else "Key metrics").font = section_font
    row_idx += 1
    metric_header = ["指标", "数值"] if lang == "zh" else ["Metric", "Value"]
    for col, text in enumerate(metric_header, start=1):
        cell = ws.cell(row_idx, col, text)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = thin
        cell.alignment = Alignment(horizontal="center")
    row_idx += 1

    numbers = _summary_numbers(db, base)
    metric_rows = [
        ("充值笔数" if lang == "zh" else "Record count",
         numbers["record_count"], "#,##0"),
        ("充值总金额" if lang == "zh" else "Total recharge amount",
         numbers["total_amount"], CURRENCY_FMT),
        ("充值人数" if lang == "zh" else "Employees recharged",
         numbers["employee_count"], "#,##0"),
        ("平均单笔金额" if lang == "zh" else "Avg recharge amount",
         numbers["avg_amount"], CURRENCY_FMT),
        ("最大单笔金额" if lang == "zh" else "Max recharge amount",
         numbers["max_amount"], CURRENCY_FMT),
        ("最小单笔金额" if lang == "zh" else "Min recharge amount",
         numbers["min_amount"], CURRENCY_FMT),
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

    # Status/result breakdown table.
    row_idx += 1
    ws.cell(row_idx, 1, "状态分布" if lang == "zh" else "Status breakdown").font = section_font
    row_idx += 1
    breakdown_header = (
        ["分类", "状态", "笔数"] if lang == "zh"
        else ["Category", "Status", "Records"]
    )
    for col, text in enumerate(breakdown_header, start=1):
        cell = ws.cell(row_idx, col, text)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = thin
        cell.alignment = Alignment(horizontal="center")
    row_idx += 1

    band_toggle = False
    for category, label, count in _code_breakdown(db, base, lang):
        ws.cell(row_idx, 1, category)
        ws.cell(row_idx, 2, label)
        count_cell = ws.cell(row_idx, 3, count)
        count_cell.number_format = "#,##0"
        count_cell.alignment = Alignment(horizontal="right")
        fill = PatternFill("solid", fgColor=BAND) if band_toggle else None
        for col in (1, 2, 3):
            c = ws.cell(row_idx, col)
            c.font = Font(name=FONT_NAME, size=10, color="334155")
            c.border = thin
            if fill:
                c.fill = fill
        band_toggle = not band_toggle
        row_idx += 1

    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 12


def _build_detail_sheet(ws, *, db: Session, base, columns: list[dict], lang: str) -> int:
    thin = _thin_border()
    header_fill = PatternFill("solid", fgColor=BLUE)
    header_font = Font(name=FONT_NAME, color="FFFFFF", bold=True, size=10)

    # Header row.
    for col, spec in enumerate(columns, start=1):
        cell = ws.cell(1, col, spec["header"])
        cell.fill = header_fill
        cell.font = header_font
        cell.border = thin
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = spec["width"]
    ws.row_dimensions[1].height = 22

    # Stream rows in batches to avoid loading every ORM object at once.
    count = 0
    for row in db.execute(base).yield_per(1000).scalars():
        excel_row = count + 2
        for col, spec in enumerate(columns, start=1):
            value = _cell_value(row, spec["key"], lang)
            cell = ws.cell(excel_row, col, value)
            cell.font = Font(name=FONT_NAME, size=10, color="334155")
            cell.border = thin
            kind = spec["kind"]
            if kind == "currency":
                cell.number_format = CURRENCY_FMT
                cell.alignment = Alignment(horizontal="right")
            elif kind == "date":
                cell.number_format = DATE_FMT
            if count % 2 == 1:
                cell.fill = PatternFill("solid", fgColor=BAND)
        count += 1

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{count + 1}"
    return count


def build_workbook(
    db: Session,
    account: str,
    *,
    preset: str,
    mode: str,
    start_date: datetime | None,
    end_date: datetime | None,
    status: str,
    keyword: str,
    company_id: int | None,
    columns: list[str],
    lang: str,
    include_summary: bool,
    include_detail: bool,
) -> bytes:
    """Return the .xlsx file as bytes for the given filtered scope."""
    base = _build_base(
        db, account,
        preset=preset, mode=mode, start_date=start_date, end_date=end_date,
        status=status, keyword=keyword, company_id=company_id,
    )
    wb = Workbook()
    default_ws = wb.active
    wb.remove(default_ws)

    if include_summary:
        ws = wb.create_sheet("汇总指标" if lang == "zh" else "Summary")
        last_sync = query_service.get_last_sync_time(db, account)
        scope = _scope_text(
            preset=preset, mode=mode, start_date=start_date,
            end_date=end_date, lang=lang,
        )
        _build_summary_sheet(
            ws, db=db, base=base, lang=lang, scope=scope,
            status=status, keyword=keyword, last_sync=last_sync,
        )

    if include_detail:
        ws = wb.create_sheet("充值明细" if lang == "zh" else "Detail")
        selected = resolve_columns(columns, lang)
        _build_detail_sheet(ws, db=db, base=base, columns=selected, lang=lang)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_filename(*, lang: str) -> str:
    """Default, safe filename (the route URL-encodes it for the header)."""
    stamp = datetime.now().strftime("%Y%m%d")
    base = "充值明细" if lang == "zh" else "RechargeExport"
    return f"{base}_{stamp}.xlsx"


def encode_content_disposition(filename: str) -> str:
    """Build a Content-Disposition header that survives non-ASCII names."""
    ascii_fallback = "export.xlsx"
    return (
        f"attachment; filename=\"{ascii_fallback}\"; "
        f"filename*=UTF-8''{quote(filename)}"
    )

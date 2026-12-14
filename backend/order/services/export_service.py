"""Excel (.xlsx) export for enterprise orders at fare-payment grain.

Builds a self-contained workbook with up to two sheets:
  1. summary  - report scope, headline metrics and a status breakdown
  2. detail   - every matching fare payment (journal_desc = '支付车费'), with
                filters and freeze panes so finance can re-sort, sum and
                reconcile

Only ride-fare deductions are exported; refunds and wallet top-ups are not
stored and never appear. Order-level aggregates (order count, distance, status
breakdown) are computed over distinct orders, while money sums the signed
fare payments (negative) so the total matches the fare deductions. Status
codes are turned into localized labels; amounts and distances stay real
numbers with Excel number formats rather than text.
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

from order.models.order import OrderRecord
from order.services import query_service, status_service

# Brand palette, mirrored from the web UI.
NAVY = "1F3A56"
BLUE = "2F76B2"
BAND = "F6F9FC"
BORDER = "D6DEE8"

FONT_NAME = "Microsoft YaHei"
CURRENCY_FMT = '"₦"#,##0.00'
DISTANCE_FMT = "#,##0.00"
DATE_FMT = "yyyy-mm-dd hh:mm"

# Localized labels for the seven derived status codes.
STATUS_LABELS: dict[str, dict[str, str]] = {
    "zh": {
        "pending": "未审批", "approved": "已审批",
        "compliant": "正常", "violation": "违规",
        "processing": "未处理", "completed": "已处理",
        "not_applicable": "—",
    },
    "en": {
        "pending": "Not approved", "approved": "Approved",
        "compliant": "Normal", "violation": "Violation",
        "processing": "Not processed", "completed": "Processed",
        "not_applicable": "N/A",
    },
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


# Each spec describes one selectable detail column. ``key`` matches the
# frontend column key; value extraction is handled in _cell_value.
def _column_specs(lang: str) -> list[dict]:
    labels = {
        "zh": {
            "id": "订单号", "employee": "用户ID",
            "driver": "司机ID", "phone": "乘客电话", "amount": "金额",
            "payTime": "支付时间", "orderTime": "下单时间",
            "startCity": "起点城市", "endCity": "终点城市",
            "startAddress": "起始详细地址", "endAddress": "终点详细地址",
            "carType": "车型", "carBrand": "品牌名称", "carNumber": "车牌号",
            "distance": "行程公里(km)", "approval": "审批状态",
            "compliance": "合规状态", "process": "处理状态",
        },
        "en": {
            "id": "Order ID", "employee": "User ID",
            "driver": "Driver ID", "phone": "Phone", "amount": "Amount",
            "payTime": "Payment time", "orderTime": "Order time",
            "startCity": "From", "endCity": "To",
            "startAddress": "Start address", "endAddress": "End address",
            "carType": "Car type", "carBrand": "Brand", "carNumber": "Plate",
            "distance": "Distance (km)", "approval": "Approval",
            "compliance": "Compliance", "process": "Process",
        },
    }[lang]
    return [
        {"key": "id", "header": labels["id"], "width": 22, "kind": "text"},
        {"key": "employee", "header": labels["employee"], "width": 12, "kind": "text"},
        {"key": "driver", "header": labels["driver"], "width": 11, "kind": "text"},
        {"key": "phone", "header": labels["phone"], "width": 15, "kind": "text"},
        {"key": "amount", "header": labels["amount"], "width": 14, "kind": "currency"},
        {"key": "payTime", "header": labels["payTime"], "width": 18, "kind": "date"},
        {"key": "orderTime", "header": labels["orderTime"], "width": 18, "kind": "date"},
        {"key": "startCity", "header": labels["startCity"], "width": 13, "kind": "text"},
        {"key": "endCity", "header": labels["endCity"], "width": 13, "kind": "text"},
        {"key": "startAddress", "header": labels["startAddress"], "width": 24, "kind": "text"},
        {"key": "endAddress", "header": labels["endAddress"], "width": 24, "kind": "text"},
        {"key": "carType", "header": labels["carType"], "width": 10, "kind": "text"},
        {"key": "carBrand", "header": labels["carBrand"], "width": 12, "kind": "text"},
        {"key": "carNumber", "header": labels["carNumber"], "width": 12, "kind": "text"},
        {"key": "distance", "header": labels["distance"], "width": 14, "kind": "distance"},
        {"key": "approval", "header": labels["approval"], "width": 11, "kind": "text"},
        {"key": "compliance", "header": labels["compliance"], "width": 11, "kind": "text"},
        {"key": "process", "header": labels["process"], "width": 11, "kind": "text"},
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
    approval: str,
    compliance: str,
    process: str,
    keyword: str,
    company_id: int | None,
):
    """Resolve scope and build the shared filtered statement (no pagination)."""
    company_scope = query_service.resolve_company_scope(db, account)
    effective_scope = query_service.resolve_effective_scope(company_scope, company_id)
    start, end = query_service.resolve_time_window(preset, mode, start_date, end_date)
    stmt = query_service._apply_filters(
        select(OrderRecord),
        effective_scope,
        start,
        end,
        approval,
        compliance,
        process,
        keyword,
    )
    return stmt.order_by(OrderRecord.pay_time.desc(), OrderRecord.id.desc())


def _distinct_order_subquery(base):
    """One row per order with its order-level flags and distance."""
    sub = base.subquery()
    return select(
        sub.c.order_id.label("order_id"),
        func.max(sub.c.distance).label("distance"),
        func.max(sub.c.audit_matched).label("audit_matched"),
        func.max(sub.c.is_approved).label("is_approved"),
        func.max(sub.c.is_violation).label("is_violation"),
        func.max(sub.c.violation_solved).label("violation_solved"),
    ).group_by(sub.c.order_id).subquery()


def _status_label(code: str, lang: str) -> str:
    return STATUS_LABELS[lang].get(code, code)


def _cell_value(row: OrderRecord, key: str, lang: str):
    """Extract a native Python value; number/date formatting is applied later."""
    if key == "id":
        return str(row.order_id)
    if key == "employee":
        return row.user_id
    if key == "driver":
        return row.driver_id if row.driver_id is not None else "—"
    if key == "phone":
        return row.phone
    if key == "amount":
        return float(query_service._display_amount(row))
    if key == "payTime":
        return row.pay_time
    if key == "orderTime":
        return row.order_create_time
    if key == "startCity":
        return row.start_city
    if key == "endCity":
        return row.end_city
    if key == "startAddress":
        return row.start_address
    if key == "endAddress":
        return row.end_address
    if key == "carType":
        return row.car_type_name
    if key == "carBrand":
        return row.car_model
    if key == "carNumber":
        return row.car_number
    if key == "distance":
        return float(row.distance)
    if key == "approval":
        return _status_label(
            status_service.approval_code(row.audit_matched, row.is_approved), lang
        )
    if key == "compliance":
        return _status_label(
            status_service.compliance_code(row.audit_matched, row.is_violation), lang
        )
    return _status_label(
        status_service.process_code(
            row.audit_matched, row.is_violation, row.violation_solved
        ),
        lang,
    )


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
    """Headline metrics: entry-level money, distinct-order count/distance."""
    sub = base.subquery()
    entry = db.execute(
        select(
            func.count(func.distinct(sub.c.order_id)),
            func.count(),
            func.coalesce(-func.sum(sub.c.amount), Decimal("0")),
            func.count(func.distinct(sub.c.user_id)),
            func.count(func.distinct(sub.c.driver_id)),
        )
    ).one()
    order_count, entry_count, net_amount, active_users, active_drivers = entry

    dsub = _distinct_order_subquery(base)
    dist = db.execute(
        select(
            func.coalesce(func.sum(dsub.c.distance), Decimal("0")),
            func.coalesce(func.avg(dsub.c.distance), Decimal("0")),
        )
    ).one()
    avg_value = (
        net_amount / order_count if order_count else Decimal("0")
    )
    return {
        "order_count": order_count,
        "entry_count": entry_count,
        "net_amount": float(net_amount),
        "avg_value": float(avg_value),
        "total_distance": float(dist[0]),
        "avg_distance": float(dist[1]),
        "active_users": active_users,
        "active_drivers": active_drivers,
    }


def _status_breakdown(db: Session, base, lang: str) -> dict[str, list[tuple]]:
    """Count distinct orders per derived status code, grouped on raw flags."""
    dsub = _distinct_order_subquery(base)
    groups = db.execute(
        select(
            dsub.c.audit_matched,
            dsub.c.is_approved,
            dsub.c.is_violation,
            dsub.c.violation_solved,
            func.count(),
        ).group_by(
            dsub.c.audit_matched,
            dsub.c.is_approved,
            dsub.c.is_violation,
            dsub.c.violation_solved,
        )
    ).all()
    buckets: dict[str, dict[str, int]] = {
        "approval": {}, "compliance": {}, "process": {}
    }
    for matched, approved, violation, solved, count in groups:
        pairs = (
            ("approval", status_service.approval_code(matched, approved)),
            ("compliance", status_service.compliance_code(matched, violation)),
            ("process", status_service.process_code(matched, violation, solved)),
        )
        for category, code in pairs:
            buckets[category][code] = buckets[category].get(code, 0) + count
    order = {
        "approval": ["pending", "approved", "not_applicable"],
        "compliance": ["compliant", "violation", "not_applicable"],
        "process": ["processing", "completed", "not_applicable"],
    }
    result: dict[str, list[tuple]] = {}
    for category, codes in order.items():
        present = buckets[category]
        result[category] = [
            (_status_label(code, lang), present[code])
            for code in codes
            if present.get(code)
        ]
    return result


def _thin_border() -> Border:
    side = Side(style="thin", color=BORDER)
    return Border(left=side, right=side, top=side, bottom=side)


def _build_summary_sheet(ws, *, db: Session, base, lang: str, scope: str,
                        keyword: str, last_sync: datetime | None) -> None:
    ws.sheet_view.showGridLines = False
    thin = _thin_border()
    navy_font = Font(name=FONT_NAME, color=NAVY, bold=True, size=14)
    section_font = Font(name=FONT_NAME, color=NAVY, bold=True, size=11)
    label_font = Font(name=FONT_NAME, color="475569", size=10)
    header_fill = PatternFill("solid", fgColor=BLUE)
    header_font = Font(name=FONT_NAME, color="FFFFFF", bold=True, size=10)

    ws.merge_cells("A1:D1")
    ws["A1"] = "订单数据导出报告" if lang == "zh" else "Order Export Report"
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
        ("订单数" if lang == "zh" else "Order count",
         numbers["order_count"], "#,##0"),
        ("扣款笔数" if lang == "zh" else "Fare payments",
         numbers["entry_count"], "#,##0"),
        ("支付金额 (GMV)" if lang == "zh" else "Fare amount (GMV)",
         numbers["net_amount"], CURRENCY_FMT),
        ("平均每单金额" if lang == "zh" else "Avg order value",
         numbers["avg_value"], CURRENCY_FMT),
        ("总里程" if lang == "zh" else "Total distance (km)",
         numbers["total_distance"], DISTANCE_FMT),
        ("平均里程" if lang == "zh" else "Avg distance (km)",
         numbers["avg_distance"], DISTANCE_FMT),
        ("活跃员工数" if lang == "zh" else "Active users",
         numbers["active_users"], "#,##0"),
        ("活跃司机数" if lang == "zh" else "Active drivers",
         numbers["active_drivers"], "#,##0"),
    ]
    for i, (label, value, fmt) in enumerate(metric_rows):
        ws.cell(row_idx, 1, label).font = Font(name=FONT_NAME, size=10, color="334155")
        value_cell = ws.cell(row_idx, 2, value)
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

    row_idx += 1
    ws.cell(row_idx, 1, "状态分布" if lang == "zh" else "Status breakdown").font = section_font
    row_idx += 1
    breakdown_header = (
        ["分类", "状态", "订单数"] if lang
        == "zh" else ["Category", "Status", "Orders"]
    )
    for col, text in enumerate(breakdown_header, start=1):
        cell = ws.cell(row_idx, col, text)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = thin
        cell.alignment = Alignment(horizontal="center")
    row_idx += 1

    category_names = {
        "approval": "审批" if lang == "zh" else "Approval",
        "compliance": "合规" if lang == "zh" else "Compliance",
        "process": "处理" if lang == "zh" else "Process",
    }
    band_toggle = False
    for category, entries in _status_breakdown(db, base, lang).items():
        for label, count in entries:
            ws.cell(row_idx, 1, category_names[category])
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

    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 12


def _build_detail_sheet(ws, *, db: Session, base, columns: list[dict], lang: str) -> int:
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
            elif kind == "distance":
                cell.number_format = DISTANCE_FMT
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
    approval: str,
    compliance: str,
    process: str,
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
        approval=approval, compliance=compliance, process=process,
        keyword=keyword, company_id=company_id,
    )
    wb = Workbook()
    wb.remove(wb.active)

    if include_summary:
        ws = wb.create_sheet("汇总指标" if lang == "zh" else "Summary")
        last_sync = query_service.get_last_sync_time(db, account)
        scope = _scope_text(
            preset=preset, mode=mode, start_date=start_date,
            end_date=end_date, lang=lang,
        )
        _build_summary_sheet(
            ws, db=db, base=base, lang=lang, scope=scope,
            keyword=keyword, last_sync=last_sync,
        )

    if include_detail:
        ws = wb.create_sheet("订单明细" if lang == "zh" else "Detail")
        selected = resolve_columns(columns, lang)
        _build_detail_sheet(ws, db=db, base=base, columns=selected, lang=lang)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_filename(*, lang: str, include_detail: bool) -> str:
    """Default, safe filename (the route URL-encodes it for the header)."""
    stamp = datetime.now().strftime("%Y%m%d")
    base = "订单明细" if lang == "zh" else "OrderExport"
    return f"{base}_{stamp}.xlsx"


def encode_content_disposition(filename: str) -> str:
    """Build a Content-Disposition header that survives non-ASCII names."""
    return (
        'attachment; filename="export.xlsx"; '
        f"filename*=UTF-8''{quote(filename)}"
    )

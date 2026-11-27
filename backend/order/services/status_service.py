"""Pure translation between raw audit flags and stable status codes.

The page never renders the tinyint flags directly. These functions encode the
business rules in one place, so both the read side and the filter side share
the exact same vocabulary.

Whether an order has reached the daily audit table matters. The audit table
(corporate_daily_audit_0610) is only refreshed once a day, so an order that
has no matching audit row is simply "not yet audited": all three columns show
a dash instead of pretending to be "not approved". ``audit_matched`` is 1 when
an audit row exists and 0 otherwise.

- Not matched (audit_matched 0): every column returns the shared dash code.
- Approval (matched): is_approved 0 -> pending, 1 -> approved.
- Compliance (matched): is_violation 0 -> compliant, 1 -> violation.
- Process (matched): only violation orders are actionable. is_violation 0 ->
  dash; otherwise violation_solved 0 -> processing, 1 -> completed.
"""

# Shared code rendered as a literal dash on every column.
DASH_CODE = "not_applicable"

# Approval codes.
APPROVAL_PENDING = "pending"
APPROVAL_APPROVED = "approved"

# Compliance codes.
COMPLIANCE_COMPLIANT = "compliant"
COMPLIANCE_VIOLATION = "violation"

# Process codes (the dash code is shared with the unmatched/non-violation cases).
PROCESS_NOT_APPLICABLE = DASH_CODE
PROCESS_PROCESSING = "processing"
PROCESS_COMPLETED = "completed"

# Process filter groups accepted by the read side.
_PROCESS_GROUPS = {
    PROCESS_NOT_APPLICABLE,
    PROCESS_PROCESSING,
    PROCESS_COMPLETED,
}


def approval_code(audit_matched: int, is_approved: int) -> str:
    """Map the match/approval flags to the stable approval code."""
    if audit_matched != 1:
        return DASH_CODE
    return APPROVAL_APPROVED if is_approved == 1 else APPROVAL_PENDING


def compliance_code(audit_matched: int, is_violation: int) -> str:
    """Map the match/compliance flags to the stable compliance code."""
    if audit_matched != 1:
        return DASH_CODE
    return COMPLIANCE_VIOLATION if is_violation == 1 else COMPLIANCE_COMPLIANT


def process_code(
    audit_matched: int, is_violation: int, violation_solved: int
) -> str:
    """Map the match/violation/process flags to the stable process code.

    Unmatched orders and non-violation orders are not actionable and return
    the shared dash code.
    """
    if audit_matched != 1 or is_violation != 1:
        return DASH_CODE
    return PROCESS_COMPLETED if violation_solved == 1 else PROCESS_PROCESSING


def approval_filter_value(code: str) -> int | None:
    """Reverse-map an approval filter code to the raw flag; None = no filter.

    Approval filters only ever match audited rows; the query layer adds the
    audit_matched = 1 constraint.
    """
    if code == APPROVAL_PENDING:
        return 0
    if code == APPROVAL_APPROVED:
        return 1
    return None


def compliance_filter_value(code: str) -> int | None:
    """Reverse-map a compliance filter code to the raw flag; None = no filter.

    Compliance filters only ever match audited rows; the query layer adds the
    audit_matched = 1 constraint.
    """
    if code == COMPLIANCE_COMPLIANT:
        return 0
    if code == COMPLIANCE_VIOLATION:
        return 1
    return None


def process_filter_group(code: str) -> str | None:
    """Validate a process filter code; None means no filter.

    The query layer expands the group into raw conditions, because the dash
    group covers both unmatched orders and audited, non-violation orders.
    """
    return code if code in _PROCESS_GROUPS else None

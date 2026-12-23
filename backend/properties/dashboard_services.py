"""Scoped, reusable aggregation for the management dashboard API."""

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, F, Q, Sum

from .models import (
    Applicant, Deposit, DepositTransaction, Lease, MaintenanceRequest,
    MaintenanceUpdate, RentPayment, RentSchedule, Tenant,
)
from .occupancy_services import authorized_properties, current_occupancy_report
from .renewal_services import renewal_alert_rows, renewal_order_key, summarize_renewal_alerts

ZERO = Decimal("0.00")


def _money(value):
    return (value or ZERO).quantize(Decimal("0.01"))


def _recent_activity(property_ids):
    """Merge a bounded set of reliable creation/payment events, omitting PII."""
    items = []
    sources = [
        (Applicant.objects.filter(listing__unit__property_id__in=property_ids)
         .values("pk", "listing__unit__property_id", property_name=F("listing__unit__property__name"), timestamp=F("created_at"))
         .order_by("-created_at", "-pk")[:8], "application_submitted", "listing__unit__property_id"),
        (Lease.objects.filter(unit__property_id__in=property_ids)
         .values("pk", "unit__property_id", property_name=F("unit__property__name"), timestamp=F("created_at"))
         .order_by("-created_at", "-pk")[:8], "lease_created", "unit__property_id"),
        (RentPayment.objects.filter(schedule__lease__unit__property_id__in=property_ids)
         .values("pk", "schedule__lease__unit__property_id", property_name=F("schedule__lease__unit__property__name"), timestamp=F("created_at"))
         .order_by("-created_at", "-pk")[:8], "rent_payment_recorded", "schedule__lease__unit__property_id"),
        (DepositTransaction.objects.filter(deposit__lease__unit__property_id__in=property_ids)
         .values("pk", "deposit__lease__unit__property_id", property_name=F("deposit__lease__unit__property__name"), timestamp=F("created_at"))
         .order_by("-created_at", "-pk")[:8], "deposit_transaction_recorded", "deposit__lease__unit__property_id"),
        (MaintenanceRequest.objects.filter(unit__property_id__in=property_ids)
         .values("pk", "unit__property_id", property_name=F("unit__property__name"), timestamp=F("created_at"))
         .order_by("-created_at", "-pk")[:8], "maintenance_request_created", "unit__property_id"),
        (MaintenanceUpdate.objects.filter(request__unit__property_id__in=property_ids)
         .values("pk", "request_id", "request__unit__property_id", property_name=F("request__unit__property__name"), timestamp=F("created_at"))
         .order_by("-created_at", "-pk")[:8], "maintenance_status_updated", "request__unit__property_id"),
    ]
    for rows, kind, property_key in sources:
        for row in rows:
            items.append({
                "type": kind,
                "record_id": row["pk"],
                "property_id": row[property_key],
                "property_name": row["property_name"],
                "timestamp": row["timestamp"],
            })
    items.sort(key=lambda item: (item["timestamp"], item["type"], item["record_id"]), reverse=True)
    return items[:15]


def build_dashboard(user, *, today, property_id=None):
    """Build all dashboard sections from the user's authorized property scope."""
    properties = authorized_properties(user)
    if property_id is not None:
        properties = properties.filter(pk=property_id)
    property_ids = list(properties.values_list("pk", flat=True))
    property_ids_query = properties.values("pk")

    occupancy = current_occupancy_report(user, property_id=property_id, today=today)
    leasing_qs = Lease.objects.filter(unit__property_id__in=property_ids_query)
    tenants_qs = Tenant.objects.filter(application__listing__unit__property_id__in=property_ids_query)
    tenant_counts = tenants_qs.aggregate(
        total=Count("pk", distinct=True),
        active=Count("pk", filter=Q(status=Tenant.Status.ACTIVE), distinct=True),
        inactive=Count("pk", filter=Q(status=Tenant.Status.INACTIVE), distinct=True),
    )
    effective = leasing_qs.filter(status=Lease.Status.ACTIVE, start_date__lte=today, end_date__gte=today)
    leasing = {
        "tenant_count": tenant_counts["total"],
        "active_tenant_count": tenant_counts["active"],
        "inactive_tenant_count": tenant_counts["inactive"],
        "draft_lease_count": leasing_qs.filter(status=Lease.Status.DRAFT).count(),
        "effective_active_lease_count": effective.count(),
        "scheduled_lease_count": leasing_qs.filter(status=Lease.Status.ACTIVE, start_date__gt=today).count(),
        "expired_lease_count": leasing_qs.filter(status=Lease.Status.EXPIRED).count(),
        "terminated_lease_count": leasing_qs.filter(status=Lease.Status.TERMINATED).count(),
        "overdue_active_lease_count": leasing_qs.filter(status=Lease.Status.ACTIVE, end_date__lt=today).count(),
    }

    application_counts = {status: 0 for status, _ in Applicant.Status.choices}
    for row in Applicant.objects.filter(listing__unit__property_id__in=property_ids_query).values("status").annotate(total=Count("pk")):
        if row["status"] in application_counts:
            application_counts[row["status"]] = row["total"]
    applications = {
        "total": sum(application_counts.values()),
        "by_status": application_counts,
        "actionable_count": application_counts[Applicant.Status.PENDING] + application_counts[Applicant.Status.UNDER_REVIEW],
    }

    schedules = RentSchedule.objects.filter(lease__unit__property_id__in=property_ids_query)
    schedule_rows = list(schedules.values("pk", "amount_due", "due_date", "is_cancelled").annotate(paid=Sum("payments__amount")))
    total_scheduled = ZERO
    total_paid = ZERO
    total_paid_all = ZERO
    cancelled_count = 0
    cancelled_payments = ZERO
    outstanding = ZERO
    overdue_outstanding = ZERO
    overdue_count = 0
    for row in schedule_rows:
        paid = _money(row["paid"])
        due = _money(row["amount_due"])
        total_paid_all += paid
        if row["is_cancelled"]:
            cancelled_count += 1
            cancelled_payments += paid
            continue
        total_scheduled += due
        total_paid += paid
        balance = max(due - paid, ZERO)
        outstanding += balance
        if balance > 0 and row["due_date"] < today:
            overdue_outstanding += balance
            overdue_count += 1
    rent = {
        "total_scheduled_rent": _money(total_scheduled),
        "total_rent_payments": _money(total_paid_all),
        "payments_on_collectible_schedules": _money(total_paid),
        "outstanding_rent": _money(outstanding),
        "overdue_outstanding_rent": _money(overdue_outstanding),
        "overdue_schedule_count": overdue_count,
        "cancelled_schedule_count": cancelled_count,
        "payments_on_cancelled_schedules": _money(cancelled_payments),
        "collection_rate": None if total_scheduled == 0 else float((total_paid * Decimal("100") / total_scheduled).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "reconciliation_warnings": (["Payments exist on cancelled rent schedules; those payments are reported separately and excluded from collectible totals."] if cancelled_payments else []),
    }

    deposits = Deposit.objects.filter(lease__unit__property_id__in=property_ids_query)
    deposit_rows = list(deposits.values("pk", "lease__security_deposit").annotate(
        received=Sum("transactions__amount", filter=Q(transactions__transaction_type=DepositTransaction.Type.PAYMENT)),
        refunded=Sum("transactions__amount", filter=Q(transactions__transaction_type=DepositTransaction.Type.REFUND)),
        deducted=Sum("transactions__amount", filter=Q(transactions__transaction_type=DepositTransaction.Type.DEDUCTION)),
    ))
    required_total = received_total = refunded_total = deducted_total = held_total = outstanding_total = ZERO
    deposit_status_counts = Counter()
    for row in deposit_rows:
        required = _money(row["lease__security_deposit"])
        received = _money(row["received"])
        refunded = _money(row["refunded"])
        deducted = _money(row["deducted"])
        held = received - refunded - deducted
        outstanding_deposit = max(required - received, ZERO)
        if required == 0:
            dep_status = Deposit.Status.NOT_REQUIRED
            held = ZERO
        elif held == 0 and (refunded or deducted):
            dep_status = Deposit.Status.SETTLED
        elif refunded or deducted:
            dep_status = Deposit.Status.PARTIALLY_SETTLED
        elif received == 0:
            dep_status = Deposit.Status.UNPAID
        elif outstanding_deposit > 0:
            dep_status = Deposit.Status.PARTIALLY_PAID
        else:
            dep_status = Deposit.Status.PAID
        deposit_status_counts[dep_status] += 1
        required_total += required
        received_total += received
        refunded_total += refunded
        deducted_total += deducted
        outstanding_total += outstanding_deposit
        held_total += held
    deposits_data = {
        "account_count": len(deposit_rows),
        "by_status": {status: deposit_status_counts[status] for status, _ in Deposit.Status.choices},
        "required_amount": _money(required_total),
        "total_received": _money(received_total),
        "outstanding_amount": _money(outstanding_total),
        "total_refunded": _money(refunded_total),
        "total_deducted": _money(deducted_total),
        "balance_held": _money(held_total),
    }

    maintenance_qs = MaintenanceRequest.objects.filter(unit__property_id__in=property_ids_query)
    maintenance_counts = {status: 0 for status, _ in MaintenanceRequest.Status.choices}
    for row in maintenance_qs.values("status").annotate(total=Count("pk")):
        maintenance_counts[row["status"]] = row["total"]
    unresolved = [MaintenanceRequest.Status.OPEN, MaintenanceRequest.Status.ASSIGNED, MaintenanceRequest.Status.IN_PROGRESS]
    maintenance = {
        "total": sum(maintenance_counts.values()),
        "by_status": maintenance_counts,
        "urgent_unresolved_count": maintenance_qs.filter(priority=MaintenanceRequest.Priority.URGENT, status__in=unresolved).count(),
    }

    alerts = renewal_alert_rows(leasing_qs.select_related("tenant", "unit", "unit__property"), today=today, days=90)
    alerts.sort(key=renewal_order_key)
    renewal_alerts = {"summary": summarize_renewal_alerts(alerts), "upcoming": alerts[:5]}

    warnings = list(occupancy["data_quality_warnings"])
    if not deposits.exists() and leasing_qs.exists():
        warnings.append("Some leases have no security deposit account; deposit totals include existing accounts only.")
    return {
        "server_date": today,
        "portfolio": {
            **occupancy["portfolio_summary"],
            "property_breakdown": occupancy["property_breakdown"],
            "conflicts": occupancy["conflicts"],
        },
        "leasing": leasing,
        "applications": applications,
        "rent": rent,
        "deposits": deposits_data,
        "maintenance": maintenance,
        "renewal_alerts": renewal_alerts,
        "recent_activity": _recent_activity(property_ids),
        "data_quality_warnings": warnings + rent["reconciliation_warnings"],
        "methodology": {
            "date": "One server-local date is used for all date-sensitive classifications in this response.",
            "portfolio": "Unit totals use current stored status; availability conflicts and discrepancies are calculated separately.",
            "leasing": "Effective leases are active leases covering server_date. Scheduled leases have active status and a future start date. Overdue active leases have an end date before server_date.",
            "rent": "Total rent payments includes payment history on every schedule. Payments on cancelled schedules are separately identified; those payments and cancelled obligations are excluded from collectible paid, outstanding and collection-rate totals. Overdue means due_date is before server_date and a positive balance remains.",
            "deposits": "Existing deposit accounts are counted across all lease statuses so historical balances remain visible. Required amount comes from Lease.security_deposit; transaction types are summed once per account. Missing deposit accounts are not inferred.",
            "maintenance": "Urgent unresolved includes urgent requests in open, assigned or in_progress status.",
            "currency": "Amounts use the project’s existing USD presentation assumption; no currency conversion is applied.",
            "scope": "All sections are filtered to authorized properties and then to the optional property filter.",
        },
    }

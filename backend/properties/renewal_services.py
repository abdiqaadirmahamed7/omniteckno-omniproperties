from datetime import timedelta

from django.utils import timezone

from .models import Lease


ALERT_WINDOWS = (7, 30, 60, 90)
PRIORITY_FILTERS = {"low", "medium", "high", "urgent", "overdue", "unprioritized"}


def renewal_priority(days_remaining):
    """Return the defined alert priority for a lease's remaining contract days."""
    if days_remaining < 0:
        return "overdue"
    if days_remaining <= 7:
        return "urgent"
    if days_remaining <= 30:
        return "high"
    if days_remaining <= 60:
        return "medium"
    if days_remaining <= 90:
        return "low"
    return None


def renewal_alert_rows(queryset, *, today=None, days=90):
    """Build alerts and successor details from an already authorized queryset."""
    today = today or timezone.localdate()
    active = list(
        queryset.filter(
            status=Lease.Status.ACTIVE,
            end_date__lte=today + timedelta(days=days),
        ).select_related(
            "tenant", "unit", "unit__property",
        ).only(
            "pk", "lease_number", "tenant_id", "tenant__full_name", "unit_id",
            "unit__unit_number", "unit__property_id", "unit__property__name",
            "start_date", "end_date", "monthly_rent", "status",
        ).order_by("end_date", "pk")
    )
    unit_ids = {lease.unit_id for lease in active}
    confirmed_leases = Lease.objects.filter(
        unit_id__in=unit_ids,
        status=Lease.Status.ACTIVE,
    ).select_related("tenant").only(
        "pk", "lease_number", "tenant_id", "tenant__full_name", "unit_id",
        "start_date", "end_date", "status",
    ).order_by("unit_id", "start_date", "end_date", "pk")
    by_unit = {}
    for lease in confirmed_leases:
        by_unit.setdefault(lease.unit_id, []).append(lease)

    rows = []
    for lease in active:
        days_remaining = (lease.end_date - today).days
        successor = next((
            candidate for candidate in by_unit.get(lease.unit_id, [])
            if candidate.pk != lease.pk and candidate.start_date > lease.end_date
        ), None)
        successor_data = None
        if successor:
            successor_data = {
                "lease_id": successor.pk,
                "lease_number": successor.lease_number,
                "tenant_id": successor.tenant_id,
                "tenant_name": successor.tenant.full_name,
                "start_date": successor.start_date,
                "end_date": successor.end_date,
                "relationship": (
                    "same_tenant" if successor.tenant_id == lease.tenant_id else "replacement_tenant"
                ),
            }
        rows.append({
            "lease_id": lease.pk,
            "lease_number": lease.lease_number,
            "tenant_id": lease.tenant_id,
            "tenant_name": lease.tenant.full_name,
            "property_id": lease.unit.property_id,
            "property_name": lease.unit.property.name,
            "unit_id": lease.unit_id,
            "unit_number": lease.unit.unit_number,
            "start_date": lease.start_date,
            "end_date": lease.end_date,
            "monthly_rent": lease.monthly_rent,
            "days_remaining": days_remaining,
            "priority": renewal_priority(days_remaining),
            "lease_status": lease.status,
            "is_effective": lease.start_date <= today <= lease.end_date,
            "successor": successor_data,
        })
    return rows


def summarize_renewal_alerts(rows):
    """Summarize all filtered alert rows before pagination, with cumulative windows."""
    summary = {
        "expiring_within_90_days": 0,
        "expiring_within_60_days": 0,
        "expiring_within_30_days": 0,
        "expiring_within_7_days": 0,
        "overdue_processing": 0,
    }
    for row in rows:
        remaining = row["days_remaining"]
        if remaining < 0:
            summary["overdue_processing"] += 1
            continue
        for window in ALERT_WINDOWS:
            if remaining <= window:
                summary[f"expiring_within_{window}_days"] += 1
    return summary


def renewal_order_key(row):
    rank = {
        "overdue": 0,
        "urgent": 1,
        "high": 2,
        "medium": 3,
        "low": 4,
        None: 5,
    }
    return rank[row["priority"]], row["end_date"], row["lease_id"]

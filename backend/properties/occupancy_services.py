import calendar
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Q
from django.utils import timezone

from .availability_services import calculate_unit_availability
from .models import Lease, Property, Unit


STATUS_KEYS = ("occupied", "available", "maintenance")
TREND_STATUSES = ("occupied", "available", "reserved", "maintenance", "unknown")
LEASE_STATUSES_FOR_AVAILABILITY = (
    Lease.Status.ACTIVE,
    Lease.Status.EXPIRED,
    Lease.Status.TERMINATED,
)


def authorized_properties(user):
    properties = Property.objects.all()
    if user.is_superuser:
        return properties
    roles = set(user.groups.values_list("name", flat=True))
    scope = Q(pk__in=[])
    if "Owner" in roles:
        scope |= Q(owner_id=user.pk)
    if "Property Manager" in roles:
        scope |= Q(manager_id=user.pk)
    return properties.filter(scope)


def report_scope(user, *, property_id=None, unit_type=None, search=None):
    """Build property and unit querysets after applying role scope first."""
    properties = authorized_properties(user)
    units = Unit.objects.filter(property__in=properties)
    if property_id is not None:
        properties = properties.filter(pk=property_id)
        units = units.filter(property_id=property_id)
    if unit_type:
        properties = properties.filter(units__unit_type=unit_type).distinct()
        units = units.filter(unit_type=unit_type)
    if search:
        properties = properties.filter(
            Q(name__icontains=search) | Q(units__unit_number__icontains=search)
        ).distinct()
        units = units.filter(
            Q(property__name__icontains=search) | Q(unit_number__icontains=search)
        )
    return properties.order_by("name", "pk"), units.select_related("property").order_by(
        "property__name", "unit_number", "pk"
    )


def percentage(numerator, denominator):
    if denominator == 0:
        return None
    value = Decimal(numerator) * Decimal("100") / Decimal(denominator)
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def summarize_unit_counts(counts):
    total = sum(counts.values())
    occupied = counts[Unit.Status.OCCUPIED]
    available = counts[Unit.Status.AVAILABLE]
    maintenance = counts[Unit.Status.MAINTENANCE]
    return {
        "total_units": total,
        "occupied_units": occupied,
        "available_units": available,
        "maintenance_units": maintenance,
        "occupancy_rate": percentage(occupied, total),
        "available_unit_rate": percentage(available, total),
        "maintenance_rate": percentage(maintenance, total),
        "occupancy_rate_excluding_maintenance": percentage(occupied, total - maintenance),
    }


def current_occupancy_report(user, *, property_id=None, unit_type=None, search=None, today=None):
    today = today or timezone.localdate()
    properties, units_queryset = report_scope(
        user, property_id=property_id, unit_type=unit_type, search=search,
    )
    property_rows = list(properties)
    units = list(units_queryset)
    counts_by_property = defaultdict(lambda: {
        Unit.Status.OCCUPIED: 0,
        Unit.Status.AVAILABLE: 0,
        Unit.Status.MAINTENANCE: 0,
    })
    portfolio_counts = {
        Unit.Status.OCCUPIED: 0,
        Unit.Status.AVAILABLE: 0,
        Unit.Status.MAINTENANCE: 0,
    }
    # Remove the property/unit ordering before aggregation so those fields do
    # not become implicit GROUP BY columns on databases such as PostgreSQL.
    count_rows = units_queryset.order_by().values("property_id", "status").annotate(total=Count("pk"))
    for row in count_rows:
        counts_by_property[row["property_id"]][row["status"]] += row["total"]
        portfolio_counts[row["status"]] += row["total"]

    lease_rows = Lease.objects.filter(
        unit_id__in=[unit.pk for unit in units],
        status__in=LEASE_STATUSES_FOR_AVAILABILITY,
        start_date__lte=today,
        end_date__gte=today,
    ).only("pk", "unit_id", "lease_number", "status", "start_date", "end_date").order_by(
        "unit_id", "start_date", "lease_number"
    )
    leases_by_unit = defaultdict(list)
    for lease in lease_rows:
        leases_by_unit[lease.unit_id].append(lease)

    property_conflicts = defaultdict(int)
    property_discrepancies = defaultdict(int)
    all_conflicts = []
    for unit in units:
        calculated = calculate_unit_availability(
            unit, leases_by_unit[unit.pk], today, today, today=today,
        )
        if calculated["has_conflicts"]:
            property_conflicts[unit.property_id] += 1
            conflict_details = calculated["conflicts"][0]["details"]
            all_conflicts.append({
                "unit_id": unit.pk,
                "unit_number": unit.unit_number,
                "property_id": unit.property_id,
                "property_name": unit.property.name,
                "stored_unit_status": unit.status,
                "calculated_availability": calculated["availability_periods"][0]["status"],
                "details": conflict_details,
            })
        if any(
            detail.get("type") == "unit_status_mismatch"
            for conflict in calculated["conflicts"]
            for detail in conflict["details"]
        ):
            property_discrepancies[unit.property_id] += 1

    property_breakdown = []
    for property_obj in property_rows:
        stats = summarize_unit_counts(counts_by_property[property_obj.pk])
        property_breakdown.append({
            "property_id": property_obj.pk,
            "property_name": property_obj.name,
            **stats,
            "availability_conflict_count": property_conflicts[property_obj.pk],
            "unit_status_discrepancy_count": property_discrepancies[property_obj.pk],
        })

    portfolio = summarize_unit_counts(portfolio_counts)
    portfolio.update({
        "total_properties": len(property_rows),
        "units_with_availability_conflicts": len(all_conflicts),
        "unit_status_discrepancies": sum(property_discrepancies.values()),
    })
    warnings = []
    if all_conflicts:
        warnings.append(
            "Some unit statuses conflict with calculated lease availability or a current maintenance restriction."
        )
    warnings.append(
        "Current stored unit statuses drive the operational overview. Calculated availability is used to identify conflicts and status discrepancies."
    )
    return {
        "portfolio_summary": portfolio,
        "property_breakdown": property_breakdown,
        "conflicts": all_conflicts,
        "data_quality_warnings": warnings,
        "matching_units": units,
    }


def _date_created(unit):
    created_at = unit.created_at
    if timezone.is_aware(created_at):
        created_at = timezone.localtime(created_at)
    return created_at.date()


def _month_end(day):
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def occupancy_trends(user, *, start_date, end_date, property_id=None, unit_type=None, granularity="daily", today=None):
    today = today or timezone.localdate()
    _, units_queryset = report_scope(
        user, property_id=property_id, unit_type=unit_type,
    )
    units = list(units_queryset)
    unit_ids = [unit.pk for unit in units]
    lease_rows = Lease.objects.filter(
        unit_id__in=unit_ids,
        status__in=LEASE_STATUSES_FOR_AVAILABILITY,
        start_date__lte=end_date,
        end_date__gte=start_date,
    ).only("pk", "unit_id", "lease_number", "status", "start_date", "end_date").order_by(
        "unit_id", "start_date", "lease_number"
    )
    leases_by_unit = defaultdict(list)
    for lease in lease_rows:
        leases_by_unit[lease.unit_id].append(lease)

    buckets = {}
    day = start_date
    while day <= end_date:
        key = day.isoformat() if granularity == "daily" else day.strftime("%Y-%m")
        if key not in buckets:
            bucket_start = day if granularity == "daily" else max(
                start_date, day.replace(day=1),
            )
            bucket_end = day if granularity == "daily" else min(end_date, _month_end(day))
            buckets[key] = {
                "bucket": key,
                "period_start": bucket_start,
                "period_end": bucket_end,
                "eligible_unit_days": 0,
                "status_unit_days": {status: 0 for status in TREND_STATUSES},
                "elapsed_unit_days": 0,
                "elapsed_status_unit_days": {status: 0 for status in TREND_STATUSES},
            }
        day += timedelta(days=1)

    for unit in units:
        available_start = max(start_date, _date_created(unit))
        if available_start > end_date:
            continue
        availability = calculate_unit_availability(
            unit,
            leases_by_unit[unit.pk],
            available_start,
            end_date,
            today=today,
        )
        for period in availability["availability_periods"]:
            day = period["start_date"]
            while day <= period["end_date"]:
                key = day.isoformat() if granularity == "daily" else day.strftime("%Y-%m")
                bucket = buckets[key]
                bucket["eligible_unit_days"] += 1
                bucket["status_unit_days"][period["status"]] += 1
                if day <= today:
                    bucket["elapsed_unit_days"] += 1
                    bucket["elapsed_status_unit_days"][period["status"]] += 1
                day += timedelta(days=1)

    output = []
    for bucket in buckets.values():
        values = bucket["status_unit_days"]
        known = sum(values[status] for status in TREND_STATUSES if status != "unknown")
        occupied = values["occupied"]
        maintenance = values["maintenance"]
        rentable_denominator = known - maintenance
        elapsed_values = bucket["elapsed_status_unit_days"]
        elapsed_known = sum(
            elapsed_values[status] for status in TREND_STATUSES if status != "unknown"
        )
        elapsed_occupied = elapsed_values["occupied"]
        elapsed_maintenance = elapsed_values["maintenance"]
        elapsed_rentable_denominator = elapsed_known - elapsed_maintenance
        output.append({
            "bucket": bucket["bucket"],
            "period_start": bucket["period_start"],
            "period_end": bucket["period_end"],
            "status_unit_days": values,
            "total_unit_days": bucket["eligible_unit_days"],
            "known_unit_days": known,
            "unknown_unit_days": values["unknown"],
            "elapsed_unit_days": bucket["elapsed_unit_days"],
            "elapsed_status_unit_days": elapsed_values,
            "elapsed_known_unit_days": elapsed_known,
            "elapsed_maintenance_unit_days": elapsed_maintenance,
            "occupancy_rate": percentage(elapsed_occupied, elapsed_known),
            "occupancy_rate_excluding_maintenance": percentage(
                elapsed_occupied, elapsed_rentable_denominator,
            ),
            "projected_reserved_unit_days": values["reserved"],
            "projected_occupancy_rate": percentage(occupied + values["reserved"], rentable_denominator),
            "data_coverage_rate": percentage(known, bucket["eligible_unit_days"]),
        })
    return output, len(units)


def csv_safe_text(value):
    text = "" if value is None else str(value)
    stripped = text.lstrip(" \t\r\n")
    if text.startswith(("\t", "\r", "\n")) or (stripped and stripped[0] in "=+-@"):
        return "'" + text
    return text

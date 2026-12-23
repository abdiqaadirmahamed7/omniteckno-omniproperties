from datetime import timedelta

from .models import Lease, Unit


LEASE_STATUSES_RELEVANT_TO_AVAILABILITY = {
    Lease.Status.ACTIVE,
    Lease.Status.EXPIRED,
    Lease.Status.TERMINATED,
}


def _lease_data(lease):
    return {
        "id": lease.pk,
        "lease_number": lease.lease_number,
        "status": lease.status,
        "start_date": lease.start_date,
        "end_date": lease.end_date,
    }


def _covers(lease, day):
    return lease.start_date <= day <= lease.end_date


def _daily_availability(unit, leases, day, today):
    leases_today = [lease for lease in leases if _covers(lease, day)]
    active = [lease for lease in leases_today if lease.status == Lease.Status.ACTIVE]
    expired_history = [
        lease for lease in leases_today
        if lease.status == Lease.Status.EXPIRED and day < today
    ]
    terminated_history = [
        lease for lease in leases_today
        if lease.status == Lease.Status.TERMINATED and day < today
    ]
    confirmed = active + expired_history

    if unit.status == Unit.Status.MAINTENANCE:
        if day < today and not confirmed:
            reason = "Historical maintenance dates are not stored, so availability cannot be determined."
            if terminated_history:
                reason += " A terminated lease also has no recorded termination date."
            return {
                "status": "unknown", "reason": reason, "leases": terminated_history,
                "conflict": False, "conflicts": [], "maintenance": True,
            }
        if day < today and confirmed:
            reason = "A lease establishes contractual occupancy; historical maintenance overlap is unknown."
            return {
                "status": "occupied", "reason": reason, "leases": confirmed,
                "conflict": False, "conflicts": [], "maintenance": True,
            }

        conflicts = [
            {
                "type": "maintenance_lease_overlap",
                "lease_id": lease.pk,
                "lease_number": lease.lease_number,
                "reason": "The unit is currently marked for maintenance during this active lease period.",
            }
            for lease in active
        ]
        return {
            "status": "maintenance",
            "reason": "The unit is currently marked for maintenance; no maintenance end date is recorded.",
            "leases": active,
            "conflict": bool(conflicts),
            "conflicts": conflicts,
            "maintenance": True,
        }

    if confirmed:
        if day > today:
            status = "reserved"
            reason = "An active lease is contractually scheduled for this date."
        else:
            status = "occupied"
            reason = "A lease contract covers this date."
        conflicts = []
        if day == today and unit.status == Unit.Status.AVAILABLE and active:
            conflicts.append({
                "type": "unit_status_mismatch",
                "reason": "An active lease covers today, but the unit is marked available.",
            })
        return {
            "status": status, "reason": reason, "leases": confirmed,
            "conflict": bool(conflicts), "conflicts": conflicts, "maintenance": False,
        }

    if terminated_history:
        lease = terminated_history[0]
        return {
            "status": "unknown",
            "reason": (
                f"Lease {lease.lease_number} was terminated, but no termination date is recorded; "
                "historical occupancy cannot be placed reliably."
            ),
            "leases": terminated_history,
            "conflict": False,
            "conflicts": [],
            "maintenance": False,
        }

    if day == today and unit.status == Unit.Status.OCCUPIED:
        return {
            "status": "occupied",
            "reason": "The unit is marked occupied, but no active lease covering today was found.",
            "leases": [],
            "conflict": True,
            "conflicts": [{
                "type": "unit_status_mismatch",
                "reason": "The unit is marked occupied without an active lease covering today.",
            }],
            "maintenance": False,
        }

    return {
        "status": "available",
        "reason": "No confirmed lease or current maintenance restriction applies on this date.",
        "leases": [],
        "conflict": False,
        "conflicts": [],
        "maintenance": False,
    }


def calculate_unit_availability(unit, leases, start_date, end_date, *, today):
    """Return compressed, date-inclusive availability periods without writing data."""
    leases = [
        lease for lease in leases
        if lease.status in LEASE_STATUSES_RELEVANT_TO_AVAILABILITY
        and lease.start_date <= end_date
        and lease.end_date >= start_date
    ]
    leases.sort(key=lambda lease: (lease.start_date, lease.lease_number))

    segments = []
    current = None
    day = start_date
    while day <= end_date:
        daily = _daily_availability(unit, leases, day, today)
        lease_rows = [_lease_data(lease) for lease in daily["leases"]]
        segment_key = (
            daily["status"], daily["reason"], daily["conflict"],
            tuple((row["id"], row["status"]) for row in lease_rows),
            daily["maintenance"],
            tuple((item.get("type"), item.get("lease_id"), item["reason"]) for item in daily["conflicts"]),
        )
        if current and current["key"] == segment_key and current["end_date"] + timedelta(days=1) == day:
            current["end_date"] = day
        else:
            current = {
                "key": segment_key,
                "start_date": day,
                "end_date": day,
                "status": daily["status"],
                "reason": daily["reason"],
                "conflict": daily["conflict"],
                "lease_ids": [row["id"] for row in lease_rows],
                "leases": lease_rows,
                "maintenance_restriction": daily["maintenance"],
                "conflicts": daily["conflicts"],
            }
            segments.append(current)
        day += timedelta(days=1)

    for segment in segments:
        segment.pop("key", None)

    relevant_leases = [_lease_data(lease) for lease in leases]
    conflicts = []
    for segment in segments:
        if not segment["conflict"]:
            continue
        conflicts.append({
            "start_date": segment["start_date"],
            "end_date": segment["end_date"],
            "details": segment["conflicts"],
        })

    is_maintenance = unit.status == Unit.Status.MAINTENANCE
    return {
        "unit": unit.pk,
        "unit_number": unit.unit_number,
        "property": unit.property_id,
        "property_name": unit.property.name,
        "unit_type": unit.unit_type,
        "monthly_rent": unit.monthly_rent,
        "current_unit_status": unit.status,
        "availability_periods": segments,
        "leases": relevant_leases,
        "maintenance_restriction": {
            "currently_restricted": is_maintenance,
            "start_date": None if is_maintenance else None,
            "end_date": None,
            "end_date_known": False if is_maintenance else None,
            "reason": (
                "The unit is currently marked maintenance, but the maintenance start and end dates are not stored."
                if is_maintenance else None
            ),
        },
        "has_conflicts": bool(conflicts),
        "conflicts": conflicts,
    }

from django.utils import timezone

from .models import Lease, Unit


def synchronize_unit_occupancy(unit, *, today=None):
    """Reflect effective active leases on a unit already locked in a transaction."""
    today = today or timezone.localdate()
    occupied = Lease.objects.filter(
        unit_id=unit.pk,
        status=Lease.Status.ACTIVE,
        start_date__lte=today,
        end_date__gte=today,
    ).exists()

    if unit.status == Unit.Status.MAINTENANCE:
        return False

    target_status = Unit.Status.OCCUPIED if occupied else Unit.Status.AVAILABLE
    if unit.status == target_status:
        return False

    unit.status = target_status
    unit.save(update_fields=["status", "updated_at"])
    return True

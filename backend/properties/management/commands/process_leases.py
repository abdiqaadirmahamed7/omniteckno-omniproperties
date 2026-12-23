from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from properties.lease_services import synchronize_unit_occupancy
from properties.models import Lease, Unit


class Command(BaseCommand):
    help = "Expire ended leases and synchronize units for leases effective today."

    def handle(self, *args, **options):
        today = timezone.localdate()
        due_unit_ids = set(
            Lease.objects.filter(
                status=Lease.Status.ACTIVE,
                end_date__lt=today,
            ).values_list("unit_id", flat=True)
        )
        due_unit_ids.update(
            Lease.objects.filter(
                status=Lease.Status.ACTIVE,
                start_date__lte=today,
                end_date__gte=today,
            ).values_list("unit_id", flat=True)
        )

        expired_count = 0
        changed_units = 0
        maintenance_conflicts = 0
        for unit_id in sorted(due_unit_ids):
            with transaction.atomic():
                unit = Unit.objects.select_for_update().get(pk=unit_id)
                ended = Lease.objects.select_for_update().filter(
                    unit_id=unit_id,
                    status=Lease.Status.ACTIVE,
                    end_date__lt=today,
                )
                for lease in ended:
                    lease.status = Lease.Status.EXPIRED
                    lease.save(update_fields=["status", "updated_at"])
                    expired_count += 1

                has_effective_lease = Lease.objects.filter(
                    unit_id=unit_id,
                    status=Lease.Status.ACTIVE,
                    start_date__lte=today,
                    end_date__gte=today,
                ).exists()
                if has_effective_lease and unit.status == Unit.Status.MAINTENANCE:
                    maintenance_conflicts += 1
                    self.stderr.write(
                        f"Unit {unit_id} remains in maintenance despite an effective lease."
                    )
                    continue
                if synchronize_unit_occupancy(unit, today=today):
                    changed_units += 1

        self.stdout.write(self.style.SUCCESS(
            f"Lease processing complete: {expired_count} expired, "
            f"{changed_units} unit status changes, "
            f"{maintenance_conflicts} maintenance conflicts."
        ))

import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import Lease, RentSchedule


CENT = Decimal("0.01")


def iter_rental_periods(lease):
    """Yield calendar-month intersections with a lease's inclusive date range.

    Partial periods use active calendar days divided by that month's actual day
    count, rounded to cents with HALF_UP. A day-of-month due date is clamped to
    the month's last day; the first partial period cannot be due before it starts.
    """
    year, month = lease.start_date.year, lease.start_date.month
    while (year, month) <= (lease.end_date.year, lease.end_date.month):
        month_start = date(year, month, 1)
        month_days = calendar.monthrange(year, month)[1]
        month_end = date(year, month, month_days)
        period_start = max(lease.start_date, month_start)
        period_end = min(lease.end_date, month_end)
        active_days = (period_end - period_start).days + 1
        amount = lease.monthly_rent
        if active_days < month_days:
            amount = (amount * Decimal(active_days) / Decimal(month_days)).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            # RentSchedule is constrained to positive amounts; preserve a one-cent
            # minimum for a non-empty partial rental period.
            amount = max(amount, CENT)
        due_day = min(lease.payment_due_day, month_days)
        due_date = date(year, month, due_day)
        if period_start == lease.start_date and due_date < period_start:
            due_date = period_start
        yield period_start, period_end, due_date, amount
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1


def generate_rent_schedules(lease):
    """Create every calendar-month obligation for a lease idempotently.

    Callers activating a lease must use this within their activation transaction.
    """
    if lease.status != Lease.Status.ACTIVE:
        return []
    created = []
    for start, end, due, amount in iter_rental_periods(lease):
        try:
            with transaction.atomic():
                schedule, was_created = RentSchedule.objects.get_or_create(
                    lease=lease,
                    period_start=start,
                    defaults={"period_end": end, "due_date": due, "amount_due": amount},
                )
        except IntegrityError:
            schedule = RentSchedule.objects.get(
                lease=lease, period_start=start
            )
            was_created = False
        if was_created:
            created.append(schedule)
    return created


def cancel_future_unpaid_schedules(lease, *, actor=None, today=None):
    """Cancel only unstarted obligations with no recorded payments.

    Paid or partially paid future periods are returned for manual reconciliation
    and are never cancelled or have their payment history changed.
    """
    today = today or timezone.localdate()
    reconciliation = []
    schedule_ids = list(
        RentSchedule.objects.select_for_update()
        .filter(lease=lease, period_start__gt=today, is_cancelled=False)
        .order_by("period_start", "pk")
        .values_list("pk", flat=True)
    )
    schedules = RentSchedule.objects.filter(pk__in=schedule_ids).order_by("period_start", "pk")
    for schedule in schedules:
        paid = schedule.payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        if paid == 0:
            schedule.is_cancelled = True
            schedule.cancelled_at = timezone.now()
            schedule.cancellation_reason = "Lease terminated before this rental period began."
            schedule.cancelled_by = actor
            schedule.save(update_fields=[
                "is_cancelled", "cancelled_at", "cancellation_reason", "cancelled_by", "updated_at",
            ])
        else:
            reconciliation.append({
                "schedule_id": schedule.pk,
                "period_start": schedule.period_start.isoformat(),
                "period_end": schedule.period_end.isoformat(),
                "total_paid": str(paid),
                "outstanding_amount": str(max(schedule.amount_due - paid, Decimal("0.00"))),
            })
    return reconciliation

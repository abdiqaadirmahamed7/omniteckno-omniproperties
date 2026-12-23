import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Invoice, Receipt, RentPayment, RentSchedule


def _invoice_snapshot(schedule, issued_date):
    lease = schedule.lease
    unit_property = lease.unit.property
    tenant = lease.tenant
    return {
        "invoice_number": f"INV-{uuid.uuid4().hex.upper()}",
        "issued_date": issued_date,
        "original_amount": schedule.amount_due,
        "due_date": schedule.due_date,
        "tenant_name": tenant.full_name,
        "tenant_email": tenant.email,
        "property_name": unit_property.name,
        "property_address": unit_property.address,
        "property_city": unit_property.city,
        "unit_number": lease.unit.unit_number,
        "lease_number": lease.lease_number,
        "period_start": schedule.period_start,
        "period_end": schedule.period_end,
    }


def generate_invoice_for_schedule(schedule, *, issued_date=None):
    """Create the immutable invoice for a rent schedule, safely and idempotently."""
    issued_date = issued_date or timezone.localdate()
    schedule = RentSchedule.objects.select_related(
        "lease", "lease__tenant", "lease__unit__property"
    ).get(pk=schedule.pk)
    defaults = _invoice_snapshot(schedule, issued_date)
    for _attempt in range(3):
        try:
            with transaction.atomic():
                invoice, _created = Invoice.objects.get_or_create(
                    rent_schedule=schedule,
                    defaults=defaults,
                )
            return invoice
        except IntegrityError:
            invoice = Invoice.objects.filter(rent_schedule=schedule).first()
            if invoice:
                return invoice
            # A unique invoice-number collision is extraordinarily unlikely;
            # regenerate a number without weakening the schedule uniqueness rule.
            defaults["invoice_number"] = f"INV-{uuid.uuid4().hex.upper()}"
    return Invoice.objects.get(rent_schedule=schedule)


def generate_receipt_for_payment(payment, *, issued_date=None):
    """Create one receipt for an already validated rent payment."""
    issued_date = issued_date or timezone.localdate()
    payment = RentPayment.objects.select_related(
        "schedule__lease", "schedule__lease__tenant", "schedule__lease__unit__property",
        "recorded_by",
    ).get(pk=payment.pk)
    invoice = generate_invoice_for_schedule(payment.schedule, issued_date=issued_date)
    if invoice.rent_schedule_id != payment.schedule_id:
        raise ValueError("The payment and invoice must belong to the same rent schedule.")

    lease = payment.schedule.lease
    unit_property = lease.unit.property
    defaults = {
        "receipt_number": f"RCT-{uuid.uuid4().hex.upper()}",
        "invoice": invoice,
        "payment_amount": payment.amount,
        "payment_date": payment.payment_date,
        "issued_date": issued_date,
        "payment_reference": payment.reference,
        "invoice_number": invoice.invoice_number,
        "lease_number": lease.lease_number,
        "tenant_name": lease.tenant.full_name,
        "property_name": unit_property.name,
        "property_address": unit_property.address,
        "property_city": unit_property.city,
        "unit_number": lease.unit.unit_number,
        "period_start": payment.schedule.period_start,
        "period_end": payment.schedule.period_end,
        "recorded_by": payment.recorded_by,
        "recorded_by_name": payment.recorded_by.username,
    }
    for _attempt in range(3):
        try:
            with transaction.atomic():
                receipt, _created = Receipt.objects.get_or_create(
                    rent_payment=payment,
                    defaults=defaults,
                )
            return receipt
        except IntegrityError:
            receipt = Receipt.objects.filter(rent_payment=payment).first()
            if receipt:
                return receipt
            defaults["receipt_number"] = f"RCT-{uuid.uuid4().hex.upper()}"
    return Receipt.objects.get(rent_payment=payment)

from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from decimal import Decimal
import uuid
from django.core.validators import MaxValueValidator
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.db.models import F, Func, Value


class Property(models.Model):

    class PropertyType(models.TextChoices):
        RESIDENTIAL = "residential", "Residential"
        COMMERCIAL = "commercial", "Commercial"
        MIXED = "mixed", "Mixed Use"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_properties"
    )

    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_properties"
    )

    name = models.CharField(max_length=150)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)

    property_type = models.CharField(
        max_length=20,
        choices=PropertyType.choices,
        default=PropertyType.RESIDENTIAL
    )

    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Properties"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["city", "is_active"]),
        ]

    def __str__(self):
        return self.name


class Unit(models.Model):

    class UnitType(models.TextChoices):
        APARTMENT = "apartment", "Apartment"
        OFFICE = "office", "Office"
        SHOP = "shop", "Shop"
        ROOM = "room", "Room"
        HOUSE = "house", "House"

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        OCCUPIED = "occupied", "Occupied"
        MAINTENANCE = "maintenance", "Maintenance"

    property = models.ForeignKey(
        Property,
        on_delete=models.PROTECT,
        related_name="units"
    )

    unit_number = models.CharField(max_length=50)

    unit_type = models.CharField(
        max_length=20,
        choices=UnitType.choices
    )

    bedrooms = models.PositiveIntegerField(default=0)
    bathrooms = models.PositiveIntegerField(default=0)

    monthly_rent = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE
    )

    description = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["unit_number"]

        constraints = [
            models.UniqueConstraint(
                fields=["property", "unit_number"],
                name="unique_property_unit"
            ),
            models.CheckConstraint(
                condition=models.Q(monthly_rent__gt=0),
                name="positive_monthly_rent"
            ),
        ]

        indexes = [
            models.Index(fields=["property", "status"]),
        ]

    def __str__(self):
        return f"{self.property.name} - {self.unit_number}"

class Listing(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Closed"

    unit = models.ForeignKey(
        Unit,
        on_delete=models.PROTECT,
        related_name="listings"
    )

    title = models.CharField(max_length=200)
    description = models.TextField()
    available_from = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT
    )

    published_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_listings"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["unit"],
                condition=models.Q(status="published"),
                name="unique_published_listing_per_unit"
            )
        ]

    def __str__(self):
        return f"{self.title} ({self.unit.unit_number})"  

class Applicant(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        UNDER_REVIEW = "under_review", "Under Review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    listing = models.ForeignKey(
        Listing,
        on_delete=models.PROTECT,
        related_name="applications"
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="rental_applications",
        null=True,
        blank=True
    )

    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=30)

    move_in_date = models.DateField()

    message = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    screening_notes = models.TextField(blank=True)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviewed_applications",
        null=True,
        blank=True
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["listing", "email"],
                name="unique_listing_applicant_email"
            ),
            models.UniqueConstraint(
                fields=["listing", "user"],
                condition=models.Q(user__isnull=False),
                name="unique_listing_applicant_user"
            ),
        ]

        indexes = [
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return self.full_name


class Tenant(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="tenant_records",
        null=True,
        blank=True,
    )
    application = models.OneToOneField(
        Applicant,
        on_delete=models.PROTECT,
        related_name="tenant",
    )
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=30)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return self.full_name


def generate_lease_number():
    return f"LSE-{uuid.uuid4().hex[:16].upper()}"


class Lease(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        EXPIRED = "expired", "Expired"
        TERMINATED = "terminated", "Terminated"

    lease_number = models.CharField(
        max_length=20,
        unique=True,
        default=generate_lease_number,
        editable=False,
    )
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.PROTECT,
        related_name="leases",
    )
    unit = models.ForeignKey(
        Unit,
        on_delete=models.PROTECT,
        related_name="leases",
    )
    start_date = models.DateField()
    end_date = models.DateField()
    monthly_rent = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    security_deposit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    payment_due_day = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    contract_terms = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_leases",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gt=F("start_date")),
                name="lease_end_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(monthly_rent__gt=0),
                name="lease_rent_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(security_deposit__gte=0),
                name="lease_deposit_nonnegative",
            ),
            models.CheckConstraint(
                condition=models.Q(payment_due_day__gte=1)
                & models.Q(payment_due_day__lte=31),
                name="lease_due_day_in_range",
            ),
            ExclusionConstraint(
                name="no_overlapping_active_unit_leases",
                expressions=[
                    ("unit", RangeOperators.EQUAL),
                    (
                        Func(
                            F("start_date"),
                            F("end_date"),
                            Value("[]"),
                            function="daterange",
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=models.Q(status="active"),
            ),
        ]
        indexes = [
            models.Index(fields=["status", "start_date", "end_date"]),
            models.Index(fields=["unit", "status"]),
        ]

    def __str__(self):
        return self.lease_number

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        deposit_amount_is_saving = update_fields is None or "security_deposit" in update_fields
        if self.pk and not self._state.adding and deposit_amount_is_saving:
            prior_amount = type(self).objects.filter(pk=self.pk).values_list(
                "security_deposit", flat=True
            ).first()
            if prior_amount is not None and prior_amount != self.security_deposit:
                deposit = Deposit.objects.filter(lease_id=self.pk).first()
                if deposit and deposit.transactions.exists():
                    raise ValidationError({
                        "security_deposit": "The deposit amount cannot change after transactions have been recorded."
                    })
        return super().save(*args, **kwargs)


class RentSchedule(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        CANCELLED = "cancelled", "Cancelled"

    lease = models.ForeignKey(
        Lease,
        on_delete=models.PROTECT,
        related_name="rent_schedules",
    )
    period_start = models.DateField()
    period_end = models.DateField()
    due_date = models.DateField()
    amount_due = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    is_cancelled = models.BooleanField(default=False)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="cancelled_rent_schedules",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["period_start", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["lease", "period_start"],
                name="unique_lease_rent_period",
            ),
            models.CheckConstraint(
                condition=models.Q(period_end__gte=models.F("period_start")),
                name="rent_period_end_not_before_start",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_due__gt=0),
                name="rent_schedule_amount_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["due_date", "is_cancelled"]),
            models.Index(fields=["period_start", "period_end"]),
        ]

    @property
    def total_paid(self):
        return self.payments.aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")

    @property
    def outstanding_amount(self):
        return max(self.amount_due - self.total_paid, Decimal("0.00"))

    @property
    def status(self):
        if self.is_cancelled:
            return self.Status.CANCELLED
        total_paid = self.total_paid
        if total_paid >= self.amount_due:
            return self.Status.PAID
        if self.due_date < timezone.localdate():
            return self.Status.OVERDUE
        if total_paid > 0:
            return self.Status.PARTIALLY_PAID
        return self.Status.PENDING

    def __str__(self):
        return f"{self.lease.lease_number}: {self.period_start} - {self.period_end}"


class RentPayment(models.Model):
    schedule = models.ForeignKey(
        RentSchedule,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    reference = models.CharField(max_length=100, blank=True)
    payment_date = models.DateField(default=timezone.localdate)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_rent_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["payment_date", "created_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="rent_payment_amount_positive",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Rent payment history is immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Rent payment history cannot be deleted.")

    def __str__(self):
        return f"Payment {self.amount} for schedule {self.schedule_id}"


def generate_invoice_number():
    return f"INV-{uuid.uuid4().hex.upper()}"


def generate_receipt_number():
    return f"RCT-{uuid.uuid4().hex.upper()}"


class Invoice(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        CANCELLED = "cancelled", "Cancelled"

    invoice_number = models.CharField(
        max_length=40, unique=True, default=generate_invoice_number, editable=False,
    )
    rent_schedule = models.OneToOneField(
        RentSchedule,
        on_delete=models.PROTECT,
        related_name="invoice",
    )
    issued_date = models.DateField(default=timezone.localdate)
    original_amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField()
    tenant_name = models.CharField(max_length=150)
    tenant_email = models.EmailField(blank=True)
    property_name = models.CharField(max_length=150)
    property_address = models.CharField(max_length=255)
    property_city = models.CharField(max_length=100)
    unit_number = models.CharField(max_length=50)
    lease_number = models.CharField(max_length=20)
    period_start = models.DateField()
    period_end = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issued_date", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(original_amount__gt=0),
                name="invoice_original_amount_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(period_end__gte=models.F("period_start")),
                name="invoice_period_end_not_before_start",
            ),
        ]
        indexes = [
            models.Index(fields=["issued_date", "due_date"]),
        ]

    @property
    def status(self):
        return self.Status.CANCELLED if self.rent_schedule.is_cancelled else self.rent_schedule.status

    @property
    def total_paid(self):
        return self.rent_schedule.total_paid

    @property
    def outstanding_balance(self):
        return self.rent_schedule.outstanding_amount

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Issued invoices are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Issued invoices cannot be deleted.")

    def __str__(self):
        return self.invoice_number


class Receipt(models.Model):
    receipt_number = models.CharField(
        max_length=40, unique=True, default=generate_receipt_number, editable=False,
    )
    rent_payment = models.OneToOneField(
        RentPayment,
        on_delete=models.PROTECT,
        related_name="receipt",
    )
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="receipts",
    )
    payment_amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField()
    issued_date = models.DateField(default=timezone.localdate)
    payment_reference = models.CharField(max_length=100, blank=True)
    invoice_number = models.CharField(max_length=40)
    lease_number = models.CharField(max_length=20)
    tenant_name = models.CharField(max_length=150)
    property_name = models.CharField(max_length=150)
    property_address = models.CharField(max_length=255)
    property_city = models.CharField(max_length=100)
    unit_number = models.CharField(max_length=50)
    period_start = models.DateField()
    period_end = models.DateField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_rent_receipts",
    )
    recorded_by_name = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issued_date", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(payment_amount__gt=0),
                name="receipt_payment_amount_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(period_end__gte=models.F("period_start")),
                name="receipt_period_end_not_before_start",
            ),
        ]
        indexes = [
            models.Index(fields=["payment_date", "issued_date"]),
        ]

    def clean(self):
        if self.invoice_id and self.rent_payment_id:
            invoice_schedule_id = Invoice.objects.filter(pk=self.invoice_id).values_list(
                "rent_schedule_id", flat=True
            ).first()
            payment_schedule_id = RentPayment.objects.filter(pk=self.rent_payment_id).values_list(
                "schedule_id", flat=True
            ).first()
            if invoice_schedule_id is not None and payment_schedule_id is not None:
                if invoice_schedule_id != payment_schedule_id:
                    raise ValidationError({
                        "invoice": "The invoice and payment must belong to the same rent schedule."
                    })

    def save(self, *args, **kwargs):
        self.clean()
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Issued receipts are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Issued receipts cannot be deleted.")

    def __str__(self):
        return self.receipt_number


def generate_maintenance_request_number():
    return f"MNT-{uuid.uuid4().hex[:16].upper()}"


class MaintenanceRequest(models.Model):
    class Category(models.TextChoices):
        PLUMBING = "plumbing", "Plumbing"
        ELECTRICAL = "electrical", "Electrical"
        HVAC = "hvac", "HVAC"
        STRUCTURAL = "structural", "Structural"
        APPLIANCES = "appliances", "Appliances"
        CLEANING = "cleaning", "Cleaning"
        OTHER = "other", "Other"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    request_number = models.CharField(
        max_length=20, unique=True, default=generate_maintenance_request_number,
        editable=False,
    )
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="maintenance_requests")
    lease = models.ForeignKey(
        Lease, on_delete=models.PROTECT, related_name="maintenance_requests",
        null=True, blank=True,
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.OPEN)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="assigned_maintenance_requests", null=True, blank=True,
    )
    estimated_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    actual_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    resolution_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="created_maintenance_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    assigned_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(estimated_cost__isnull=True) | models.Q(estimated_cost__gte=0),
                name="maintenance_estimated_cost_nonnegative",
            ),
            models.CheckConstraint(
                condition=models.Q(actual_cost__isnull=True) | models.Q(actual_cost__gte=0),
                name="maintenance_actual_cost_nonnegative",
            ),
            models.CheckConstraint(
                condition=models.Q(category__in=[
                    "plumbing", "electrical", "hvac", "structural", "appliances", "cleaning", "other",
                ]),
                name="maintenance_category_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=["low", "medium", "high", "urgent"]),
                name="maintenance_priority_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["open", "assigned", "in_progress", "completed", "cancelled"]),
                name="maintenance_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "priority", "created_at"]),
            models.Index(fields=["unit", "status"]),
            models.Index(fields=["assigned_to", "status"]),
            models.Index(fields=["created_at"]),
        ]

    @property
    def tenant(self):
        return self.lease.tenant if self.lease_id else None

    def __str__(self):
        return f"{self.request_number}: {self.title}"


class MaintenanceUpdate(models.Model):
    request = models.ForeignKey(
        MaintenanceRequest, on_delete=models.PROTECT, related_name="history",
    )
    previous_status = models.CharField(
        max_length=15, choices=MaintenanceRequest.Status.choices, blank=True,
    )
    new_status = models.CharField(max_length=15, choices=MaintenanceRequest.Status.choices)
    comment = models.TextField()
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="maintenance_updates",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["request", "created_at"])]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Maintenance activity history is immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Maintenance activity history cannot be deleted.")

    def __str__(self):
        return f"{self.request.request_number}: {self.created_at}"


class Deposit(models.Model):
    """Financial account for the security deposit attached to one lease."""

    lease = models.OneToOneField(
        Lease,
        on_delete=models.PROTECT,
        related_name="deposit",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["lease_id"]

    class Status(models.TextChoices):
        NOT_REQUIRED = "not_required", "Not Required"
        UNPAID = "unpaid", "Unpaid"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        PARTIALLY_SETTLED = "partially_settled", "Partially Settled"
        SETTLED = "settled", "Settled"

    @property
    def required_amount(self):
        return self.lease.security_deposit

    @property
    def total_received(self):
        return self.transactions.filter(
            transaction_type=DepositTransaction.Type.PAYMENT
        ).aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")

    @property
    def total_refunded(self):
        return self.transactions.filter(
            transaction_type=DepositTransaction.Type.REFUND
        ).aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")

    @property
    def total_deducted(self):
        return self.transactions.filter(
            transaction_type=DepositTransaction.Type.DEDUCTION
        ).aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")

    @property
    def outstanding_amount(self):
        return max(self.required_amount - self.total_received, Decimal("0.00"))

    @property
    def balance_held(self):
        return self.total_received - self.total_refunded - self.total_deducted

    @property
    def status(self):
        if self.required_amount == 0:
            return self.Status.NOT_REQUIRED
        if self.balance_held == 0 and (self.total_refunded or self.total_deducted):
            return self.Status.SETTLED
        if self.total_refunded or self.total_deducted:
            return self.Status.PARTIALLY_SETTLED
        if self.total_received == 0:
            return self.Status.UNPAID
        if self.outstanding_amount > 0:
            return self.Status.PARTIALLY_PAID
        return self.Status.PAID

    def __str__(self):
        return f"Deposit for {self.lease.lease_number}"


class DepositTransaction(models.Model):
    class Type(models.TextChoices):
        PAYMENT = "payment", "Payment"
        REFUND = "refund", "Refund"
        DEDUCTION = "deduction", "Deduction"

    deposit = models.ForeignKey(
        Deposit,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    transaction_type = models.CharField(max_length=10, choices=Type.choices)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_deposit_transactions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="deposit_transaction_amount_positive"),
        ]

    def __str__(self):
        return f"{self.get_transaction_type_display()} {self.amount} ({self.deposit_id})"

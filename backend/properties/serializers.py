from rest_framework import serializers
from decimal import Decimal
from django.db.models import Q
from .models import Property, Unit
from .models import (
    Property, Unit, Listing, Applicant, Tenant, Lease, Deposit, DepositTransaction,
    RentSchedule, RentPayment,
    Invoice, Receipt,
    MaintenanceRequest, MaintenanceUpdate,
)
from django.utils import timezone

class PropertySerializer(serializers.ModelSerializer):

    owner_name = serializers.CharField(
        source="owner.username",
        read_only=True
    )

    manager_name = serializers.CharField(
        source="manager.username",
        read_only=True,
        default=None
    )

    total_units = serializers.IntegerField(
        source="units.count",
        read_only=True
    )

    class Meta:
        model = Property

        fields = [
            "id",
            "name",
            "address",
            "city",
            "property_type",
            "description",
            "owner",
            "owner_name",
            "manager",
            "manager_name",
            "total_units",
            "is_active",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "owner",
            "created_at",
            "updated_at",
        ]

    def validate_manager(self, manager):
        if manager and not manager.groups.filter(
            name="Property Manager"
        ).exists():
            raise serializers.ValidationError(
                "Select a user with the Property Manager role."
            )

        return manager

    def validate(self, attrs):
        user = self.context["request"].user

        if (
            "manager" in attrs
            and not user.is_superuser
            and not user.groups.filter(name="Owner").exists()
        ):
            raise serializers.ValidationError({
                "manager": "Only owners can assign managers."
            })

        return attrs

class UnitSerializer(serializers.ModelSerializer):

    property_name = serializers.CharField(
        source="property.name",
        read_only=True
    )

    class Meta:
        model = Unit

        fields = [
            "id",
            "property",
            "property_name",
            "unit_number",
            "unit_type",
            "bedrooms",
            "bathrooms",
            "monthly_rent",
            "status",
            "description",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "created_at",
            "updated_at",
        ]

    def validate_property(self, property):
        user = self.context["request"].user

        if not property.is_active:
            raise serializers.ValidationError(
                "This property is inactive."
            )

        if user.is_superuser:
            return property

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        allowed = (
            ("Owner" in roles and property.owner_id == user.id)
            or
            (
                "Property Manager" in roles
                and property.manager_id == user.id
            )
        )

        if not allowed:
            raise serializers.ValidationError(
                "You cannot manage units for this property."
            )

        return property

    def validate(self, attrs):
        if self.instance:
            if (
                "property" in attrs
                and attrs["property"].id != self.instance.property_id
            ):
                raise serializers.ValidationError({
                    "property": "A unit cannot be moved to another property."
                })

        return attrs   

class ListingSerializer(serializers.ModelSerializer):

    unit_number = serializers.CharField(
        source="unit.unit_number",
        read_only=True
    )

    property_name = serializers.CharField(
        source="unit.property.name",
        read_only=True
    )

    monthly_rent = serializers.DecimalField(
        source="unit.monthly_rent",
        max_digits=12,
        decimal_places=2,
        read_only=True
    )

    unit_status = serializers.CharField(
        source="unit.status",
        read_only=True
    )

    class Meta:
        model = Listing

        fields = [
            "id",
            "unit",
            "unit_number",
            "property_name",
            "monthly_rent",
            "unit_status",
            "title",
            "description",
            "available_from",
            "status",
            "published_at",
            "created_by",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "status",
            "published_at",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def validate_unit(self, unit):
        user = self.context["request"].user
        property = unit.property

        if not property.is_active:
            raise serializers.ValidationError(
                "This property is inactive."
            )

        if self.instance and unit.id != self.instance.unit_id:
            raise serializers.ValidationError(
                "The listing unit cannot be changed."
            )

        if user.is_superuser:
            return unit

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        allowed = (
            ("Owner" in roles and property.owner_id == user.id)
            or
            (
                "Property Manager" in roles
                and property.manager_id == user.id
            )
        )

        if not allowed:
            raise serializers.ValidationError(
                "You cannot manage listings for this unit."
            )

        return unit     
class AvailableListingSerializer(serializers.ModelSerializer):
    """Advertised fields permitted for authenticated tenant discovery."""

    property_name = serializers.CharField(source="unit.property.name", read_only=True)
    city = serializers.CharField(source="unit.property.city", read_only=True)
    unit_number = serializers.CharField(source="unit.unit_number", read_only=True)
    unit_type = serializers.CharField(source="unit.unit_type", read_only=True)
    bedrooms = serializers.IntegerField(source="unit.bedrooms", read_only=True)
    bathrooms = serializers.IntegerField(source="unit.bathrooms", read_only=True)
    monthly_rent = serializers.DecimalField(
        source="unit.monthly_rent", max_digits=12, decimal_places=2, read_only=True,
    )

    class Meta:
        model = Listing
        fields = [
            "id", "title", "description", "property_name", "city", "unit_number",
            "unit_type", "bedrooms", "bathrooms", "monthly_rent", "available_from",
        ]


class ApplicantSerializer(serializers.ModelSerializer):

    listing_title = serializers.CharField(
        source="listing.title",
        read_only=True
    )

    unit_number = serializers.CharField(
        source="listing.unit.unit_number",
        read_only=True
    )

    property_name = serializers.CharField(
        source="listing.unit.property.name",
        read_only=True
    )

    class Meta:
        model = Applicant

        fields = [
            "id",
            "listing",
            "listing_title",
            "unit_number",
            "property_name",
            "user",
            "full_name",
            "email",
            "phone",
            "move_in_date",
            "message",
            "status",
            "screening_notes",
            "reviewed_by",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "user",
            "status",
            "screening_notes",
            "reviewed_by",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]

        validators = []

    def validate(self, attrs):
        user = self.context["request"].user

        listing = attrs.get(
            "listing",
            getattr(self.instance, "listing", None)
        )

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        property = listing.unit.property

        manager = (
            user.is_superuser
            or ("Owner" in roles and property.owner_id == user.id)
            or (
                "Property Manager" in roles
                and property.manager_id == user.id
            )
        )

        if not manager and "Tenant" not in roles:
            raise serializers.ValidationError(
                "You cannot submit this application."
            )

        if self.instance:
            if self.instance.status != Applicant.Status.PENDING:
                raise serializers.ValidationError(
                    "Only pending applications can be edited."
                )

            if listing.id != self.instance.listing_id:
                raise serializers.ValidationError({
                    "listing": "The listing cannot be changed."
                })

        if listing.status != Listing.Status.PUBLISHED:
            raise serializers.ValidationError({
                "listing": "This listing is not published."
            })

        if (
            not property.is_active
            or listing.unit.status != Unit.Status.AVAILABLE
        ):
            raise serializers.ValidationError({
                "listing": "This unit is not available."
            })

        move_in_date = attrs.get(
            "move_in_date",
            getattr(self.instance, "move_in_date", None)
        )

        if move_in_date < timezone.localdate():
            raise serializers.ValidationError({
                "move_in_date": "Move-in date cannot be in the past."
            })

        if move_in_date < listing.available_from:
            raise serializers.ValidationError({
                "move_in_date": "The unit is not available on this date."
            })

        email = attrs.get(
            "email",
            getattr(self.instance, "email", "")
        ).strip().lower()

        if not manager:
            if not user.email:
                raise serializers.ValidationError({
                    "email": "Your account requires an email address."
                })

            email = user.email.strip().lower()

        attrs["email"] = email

        duplicates = Applicant.objects.filter(
            listing=listing,
            email__iexact=email
        )

        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)

        if duplicates.exists():
            raise serializers.ValidationError({
                "email": "An application already exists for this listing."
            })

        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = self.context["request"].user

        property = instance.listing.unit.property

        manager = (
            user.is_superuser
            or (
                user.groups.filter(name="Owner").exists()
                and property.owner_id == user.id
            )
            or (
                user.groups.filter(name="Property Manager").exists()
                and property.manager_id == user.id
            )
        )

        if not manager:
            data.pop("screening_notes", None)
            data.pop("reviewed_by", None)

        return data    


class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = [
            "id", "application", "user", "full_name", "email", "phone",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "application", "user", "full_name", "email", "phone",
            "created_at", "updated_at",
        ]


class LeaseSerializer(serializers.ModelSerializer):
    tenant_name = serializers.CharField(source="tenant.full_name", read_only=True)
    unit_number = serializers.CharField(source="unit.unit_number", read_only=True)
    property_name = serializers.CharField(source="unit.property.name", read_only=True)
    monthly_rent = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False,
    )

    class Meta:
        model = Lease
        fields = [
            "id", "lease_number", "tenant", "tenant_name", "unit",
            "unit_number", "property_name", "start_date", "end_date",
            "monthly_rent", "security_deposit", "payment_due_day", "status",
            "contract_terms", "created_by", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "lease_number", "tenant_name", "unit_number", "property_name",
            "status", "created_by", "created_at", "updated_at",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if not request:
            return

        user = request.user
        if user.is_superuser:
            property_scope = Q()
        else:
            roles = set(user.groups.values_list("name", flat=True))
            property_scope = Q(pk__in=[])
            if "Owner" in roles:
                property_scope |= Q(owner=user)
            if "Property Manager" in roles:
                property_scope |= Q(manager=user)

        if "tenant" in self.fields:
            self.fields["tenant"].queryset = Tenant.objects.filter(
                Q(application__listing__unit__property__in=Property.objects.filter(property_scope))
                if not user.is_superuser else Q()
            )
        if "unit" in self.fields:
            self.fields["unit"].queryset = Unit.objects.filter(
                Q(property__in=Property.objects.filter(property_scope))
                if not user.is_superuser else Q()
            )

        if self.instance:
            self.fields["tenant"].read_only = True
            self.fields["unit"].read_only = True

    def validate(self, attrs):
        tenant = attrs.get("tenant", getattr(self.instance, "tenant", None))
        unit = attrs.get("unit", getattr(self.instance, "unit", None))
        start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))

        if self.instance and self.instance.status != Lease.Status.DRAFT:
            raise serializers.ValidationError(
                "Only draft leases can be edited. Active contracts are locked."
            )
        if self.instance and "security_deposit" in attrs:
            existing = getattr(self.instance, "deposit", None)
            if existing and existing.transactions.exists():
                if attrs["security_deposit"] != self.instance.security_deposit:
                    raise serializers.ValidationError({
                        "security_deposit": "The deposit amount cannot change after transactions have been recorded."
                    })
        if tenant.status != Tenant.Status.ACTIVE:
            raise serializers.ValidationError({"tenant": "Only active tenants can enter a lease."})
        if tenant.application.status != Applicant.Status.APPROVED:
            raise serializers.ValidationError({
                "tenant": "The tenant's originating application must be approved."
            })
        if tenant.application.listing.unit_id != unit.pk:
            raise serializers.ValidationError({
                "unit": "The unit must match the tenant's approved application."
            })
        if start_date < timezone.localdate():
            raise serializers.ValidationError({"start_date": "Lease start date cannot be in the past."})
        if end_date <= start_date:
            raise serializers.ValidationError({"end_date": "Lease end date must be after the start date."})

        if "monthly_rent" not in attrs and not self.instance:
            attrs["monthly_rent"] = unit.monthly_rent
        monthly_rent = attrs.get("monthly_rent", getattr(self.instance, "monthly_rent", None))
        if monthly_rent is None or monthly_rent <= 0:
            raise serializers.ValidationError({"monthly_rent": "Monthly rent must be greater than zero."})

        deposit = attrs.get(
            "security_deposit",
            getattr(self.instance, "security_deposit", None),
        )
        if deposit is None or deposit < 0:
            raise serializers.ValidationError({
                "security_deposit": "Security deposit cannot be negative."
            })

        due_day = attrs.get(
            "payment_due_day",
            getattr(self.instance, "payment_due_day", None),
        )
        if due_day is None or not 1 <= due_day <= 31:
            raise serializers.ValidationError({
                "payment_due_day": "Payment due day must be between 1 and 31."
            })
        return attrs


class DepositSerializer(serializers.ModelSerializer):
    lease_number = serializers.CharField(source="lease.lease_number", read_only=True)
    lease_id = serializers.IntegerField(read_only=True)
    tenant = serializers.IntegerField(source="lease.tenant_id", read_only=True)
    tenant_name = serializers.CharField(source="lease.tenant.full_name", read_only=True)
    property_name = serializers.CharField(source="lease.unit.property.name", read_only=True)
    unit = serializers.IntegerField(source="lease.unit_id", read_only=True)
    unit_number = serializers.CharField(source="lease.unit.unit_number", read_only=True)
    required_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    total_received = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    total_refunded = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    total_deducted = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    outstanding_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    balance_held = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    status = serializers.CharField(read_only=True)

    class Meta:
        model = Deposit
        fields = [
            "id", "lease", "lease_id", "lease_number", "tenant", "tenant_name",
            "property_name", "unit", "unit_number", "required_amount",
            "total_received", "total_refunded", "total_deducted",
            "outstanding_amount", "balance_held", "status", "created_at", "updated_at",
        ]
        read_only_fields = fields


class DepositTransactionSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model = DepositTransaction
        fields = [
            "id", "deposit", "transaction_type", "amount", "reference",
            "notes", "recorded_by", "recorded_by_name", "created_at",
        ]
        read_only_fields = ["id", "deposit", "recorded_by", "recorded_by_name", "created_at"]

    def validate(self, attrs):
        if attrs.get("transaction_type") == DepositTransaction.Type.DEDUCTION and not attrs.get("notes", "").strip():
            raise serializers.ValidationError({"notes": "A reason is required for deductions."})
        return attrs


class RentScheduleSerializer(serializers.ModelSerializer):
    lease_number = serializers.CharField(source="lease.lease_number", read_only=True)
    tenant = serializers.IntegerField(source="lease.tenant_id", read_only=True)
    tenant_name = serializers.CharField(source="lease.tenant.full_name", read_only=True)
    property = serializers.IntegerField(source="lease.unit.property_id", read_only=True)
    property_name = serializers.CharField(source="lease.unit.property.name", read_only=True)
    unit = serializers.IntegerField(source="lease.unit_id", read_only=True)
    unit_number = serializers.CharField(source="lease.unit.unit_number", read_only=True)
    total_paid = serializers.SerializerMethodField()
    outstanding_amount = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    class Meta:
        model = RentSchedule
        fields = [
            "id", "lease", "lease_number", "tenant", "tenant_name", "property",
            "property_name", "unit", "unit_number", "period_start", "period_end",
            "due_date", "amount_due", "total_paid", "outstanding_amount", "status",
            "is_cancelled", "cancelled_at", "cancellation_reason", "cancelled_by",
            "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_total_paid(self, obj):
        paid = getattr(obj, "_total_paid_value", None)
        return obj.total_paid if paid is None else paid

    def get_outstanding_amount(self, obj):
        paid = getattr(obj, "_total_paid_value", None)
        if paid is None:
            paid = obj.total_paid
        return max(obj.amount_due - paid, Decimal("0.00"))

    def get_status(self, obj):
        return getattr(obj, "_computed_status", None) or obj.status


class RentPaymentSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model = RentPayment
        fields = [
            "id", "schedule", "amount", "reference", "payment_date", "notes",
            "recorded_by", "recorded_by_name", "created_at",
        ]
        read_only_fields = ["id", "schedule", "recorded_by", "recorded_by_name", "created_at"]


class RentPaymentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = RentPayment
        fields = ["amount", "reference", "payment_date", "notes"]


class InvoiceSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    total_paid = serializers.SerializerMethodField()
    outstanding_balance = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id", "invoice_number", "rent_schedule", "issued_date", "original_amount",
            "due_date", "tenant_name", "tenant_email", "property_name", "property_address",
            "property_city", "unit_number", "lease_number", "period_start", "period_end",
            "total_paid", "outstanding_balance", "status", "created_at",
        ]
        read_only_fields = fields

    def get_total_paid(self, obj):
        paid = getattr(obj, "_total_paid_value", None)
        paid = obj.total_paid if paid is None else paid
        return f"{paid:.2f}"

    def get_outstanding_balance(self, obj):
        paid = getattr(obj, "_total_paid_value", None)
        if paid is None:
            paid = obj.total_paid
        return f"{max(obj.rent_schedule.amount_due - paid, Decimal('0.00')):.2f}"

    def get_status(self, obj):
        return getattr(obj, "_computed_status", None) or obj.status


class ReceiptSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Receipt
        fields = [
            "id", "receipt_number", "rent_payment", "invoice", "invoice_number",
            "payment_amount", "payment_date", "issued_date", "payment_reference",
            "lease_number", "tenant_name", "property_name", "property_address",
            "property_city", "unit_number", "period_start", "period_end",
            "recorded_by", "recorded_by_name", "created_at",
        ]
        read_only_fields = fields

    def get_recorded_by_name(self, obj):
        return obj.recorded_by_name or obj.recorded_by.username


class MaintenanceRequestSerializer(serializers.ModelSerializer):
    property = serializers.IntegerField(source="unit.property_id", read_only=True)
    property_name = serializers.CharField(source="unit.property.name", read_only=True)
    unit_number = serializers.CharField(source="unit.unit_number", read_only=True)
    tenant = serializers.SerializerMethodField()
    tenant_name = serializers.SerializerMethodField()
    assigned_to_name = serializers.CharField(source="assigned_to.username", read_only=True, allow_null=True)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = MaintenanceRequest
        fields = [
            "id", "request_number", "unit", "unit_number", "property", "property_name",
            "lease", "tenant", "tenant_name", "title", "description", "category",
            "priority", "status", "assigned_to", "assigned_to_name", "estimated_cost",
            "actual_cost", "resolution_notes", "created_by", "created_by_name",
            "created_at", "updated_at", "assigned_at", "started_at", "completed_at",
        ]
        read_only_fields = [
            "id", "request_number", "property", "property_name", "unit_number",
            "tenant", "tenant_name", "status", "assigned_to", "assigned_to_name",
            "created_by", "created_by_name", "created_at", "updated_at",
            "assigned_at", "started_at", "completed_at",
        ]

    def get_tenant(self, obj):
        return obj.lease.tenant_id if obj.lease_id else None

    def get_tenant_name(self, obj):
        return obj.lease.tenant.full_name if obj.lease_id else None

    def validate(self, attrs):
        request = self.context["request"]
        user = request.user
        roles = set(user.groups.values_list("name", flat=True))
        is_tenant_only = "Tenant" in roles and not user.is_superuser and not roles.intersection(
            {"Owner", "Property Manager"}
        )
        if not self.instance:
            controlled_fields = {
                "status", "assigned_to", "assigned_at", "started_at", "completed_at", "created_by",
            }
            if is_tenant_only:
                controlled_fields.update({"priority", "estimated_cost", "actual_cost", "resolution_notes"})
            supplied = controlled_fields.intersection(self.initial_data.keys())
            if supplied:
                raise serializers.ValidationError({
                    field: "This field is controlled by the maintenance workflow."
                    for field in sorted(supplied)
                })
        protected = {
            "id", "status", "assigned_to", "assigned_at", "started_at", "completed_at",
            "created_by", "created_at", "updated_at", "request_number",
        }
        if self.instance:
            protected.update({"unit", "lease"})
            changed = protected.intersection(self.initial_data.keys())
            if changed:
                raise serializers.ValidationError({
                    field: "This field can only be changed through the dedicated maintenance workflow."
                    for field in sorted(changed)
                })

        unit = attrs.get("unit", getattr(self.instance, "unit", None))
        lease = attrs.get("lease", getattr(self.instance, "lease", None))
        if lease and lease.unit_id != unit.pk:
            raise serializers.ValidationError({"lease": "The selected lease must belong to the selected unit."})

        if user.is_superuser:
            property_is_scoped = True
        else:
            property_is_scoped = (
                ("Owner" in roles and unit.property.owner_id == user.pk)
                or ("Property Manager" in roles and unit.property.manager_id == user.pk)
            )

        if is_tenant_only:
            today = timezone.localdate()
            if not lease:
                raise serializers.ValidationError({"lease": "Select an active lease for this maintenance request."})
            if lease.tenant.user_id != user.pk:
                raise serializers.ValidationError({"lease": "You may only submit requests for your own lease."})
            if lease.tenant.status != Tenant.Status.ACTIVE:
                raise serializers.ValidationError({"lease": "Your tenant account must be active."})
            if lease.status != Lease.Status.ACTIVE or not lease.start_date <= today <= lease.end_date:
                raise serializers.ValidationError({"lease": "Requests require an active lease covering today."})
        elif not property_is_scoped:
            raise serializers.ValidationError({"unit": "You cannot manage maintenance for this property."})

        return attrs


class MaintenanceUpdateSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.CharField(source="updated_by.username", read_only=True)

    class Meta:
        model = MaintenanceUpdate
        fields = [
            "id", "request", "previous_status", "new_status", "comment",
            "updated_by", "updated_by_name", "created_at",
        ]
        read_only_fields = fields


class AvailabilityLeaseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    lease_number = serializers.CharField()
    status = serializers.CharField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()


class AvailabilityPeriodSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    status = serializers.ChoiceField(choices=[
        ("available", "Available"), ("occupied", "Occupied"),
        ("reserved", "Reserved"), ("maintenance", "Maintenance"),
        ("unknown", "Unknown"),
    ])
    reason = serializers.CharField()
    conflict = serializers.BooleanField()
    lease_ids = serializers.ListField(child=serializers.IntegerField())
    leases = AvailabilityLeaseSerializer(many=True)
    maintenance_restriction = serializers.BooleanField()
    conflicts = serializers.ListField(child=serializers.DictField())


class AvailabilityUnitSerializer(serializers.Serializer):
    unit = serializers.IntegerField()
    unit_number = serializers.CharField()
    property = serializers.IntegerField()
    property_name = serializers.CharField()
    unit_type = serializers.CharField()
    monthly_rent = serializers.DecimalField(max_digits=12, decimal_places=2)
    current_unit_status = serializers.CharField()
    availability_periods = AvailabilityPeriodSerializer(many=True)
    leases = AvailabilityLeaseSerializer(many=True)
    maintenance_restriction = serializers.DictField()
    has_conflicts = serializers.BooleanField()
    conflicts = serializers.ListField(child=serializers.DictField())


class RenewalSuccessorSerializer(serializers.Serializer):
    lease_id = serializers.IntegerField()
    lease_number = serializers.CharField()
    tenant_id = serializers.IntegerField()
    tenant_name = serializers.CharField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    relationship = serializers.ChoiceField(choices=[
        ("same_tenant", "Same tenant"),
        ("replacement_tenant", "Replacement tenant"),
    ])


class RenewalAlertSerializer(serializers.Serializer):
    lease_id = serializers.IntegerField()
    lease_number = serializers.CharField()
    tenant_id = serializers.IntegerField()
    tenant_name = serializers.CharField()
    property_id = serializers.IntegerField()
    property_name = serializers.CharField()
    unit_id = serializers.IntegerField()
    unit_number = serializers.CharField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    monthly_rent = serializers.DecimalField(max_digits=12, decimal_places=2)
    days_remaining = serializers.IntegerField()
    priority = serializers.ChoiceField(
        choices=[("overdue", "Overdue"), ("urgent", "Urgent"), ("high", "High"),
                 ("medium", "Medium"), ("low", "Low")],
        allow_null=True,
    )
    lease_status = serializers.CharField()
    is_effective = serializers.BooleanField()
    successor = RenewalSuccessorSerializer(allow_null=True)


class OccupancyPropertySerializer(serializers.Serializer):
    property_id = serializers.IntegerField()
    property_name = serializers.CharField()
    total_units = serializers.IntegerField()
    occupied_units = serializers.IntegerField()
    available_units = serializers.IntegerField()
    maintenance_units = serializers.IntegerField()
    occupancy_rate = serializers.FloatField(allow_null=True)
    available_unit_rate = serializers.FloatField(allow_null=True)
    maintenance_rate = serializers.FloatField(allow_null=True)
    occupancy_rate_excluding_maintenance = serializers.FloatField(allow_null=True)
    availability_conflict_count = serializers.IntegerField()
    unit_status_discrepancy_count = serializers.IntegerField()


class OccupancyTrendBucketSerializer(serializers.Serializer):
    bucket = serializers.CharField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    status_unit_days = serializers.DictField(child=serializers.IntegerField())
    total_unit_days = serializers.IntegerField()
    known_unit_days = serializers.IntegerField()
    unknown_unit_days = serializers.IntegerField()
    elapsed_unit_days = serializers.IntegerField()
    elapsed_status_unit_days = serializers.DictField(child=serializers.IntegerField())
    elapsed_known_unit_days = serializers.IntegerField()
    elapsed_maintenance_unit_days = serializers.IntegerField()
    occupancy_rate = serializers.FloatField(allow_null=True)
    occupancy_rate_excluding_maintenance = serializers.FloatField(allow_null=True)
    projected_reserved_unit_days = serializers.IntegerField()
    projected_occupancy_rate = serializers.FloatField(allow_null=True)
    data_coverage_rate = serializers.FloatField(allow_null=True)

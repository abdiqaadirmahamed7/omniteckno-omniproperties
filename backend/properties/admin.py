from django.contrib import admin
from django import forms
from .models import (
    Property, Unit, Tenant, Lease, Deposit, DepositTransaction,
    RentSchedule, RentPayment,
    Invoice, Receipt,
    MaintenanceRequest, MaintenanceUpdate,
)


class TenantAdminForm(forms.ModelForm):
    class Meta:
        model = Tenant
        fields = "__all__"

    def clean_status(self):
        next_status = self.cleaned_data["status"]
        if (
            self.instance.pk
            and next_status == Tenant.Status.INACTIVE
            and self.instance.leases.filter(status=Lease.Status.ACTIVE).exists()
        ):
            raise forms.ValidationError(
                "Terminate active or scheduled leases before deactivating this tenant."
            )
        return next_status


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = (
        "name", "city", "property_type",
        "owner", "manager", "is_active"
    )
    search_fields = ("name", "city", "address")
    list_filter = ("property_type", "is_active")


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = (
        "unit_number", "property", "unit_type",
        "monthly_rent", "status"
    )
    search_fields = ("unit_number", "property__name")
    list_filter = ("unit_type", "status")


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    form = TenantAdminForm
    list_display = ("full_name", "email", "phone", "status", "application", "created_at")
    search_fields = ("full_name", "email", "phone")
    list_filter = ("status",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Lease)
class LeaseAdmin(admin.ModelAdmin):
    list_display = (
        "lease_number", "tenant", "unit", "start_date", "end_date", "status",
    )
    search_fields = (
        "lease_number", "tenant__full_name", "unit__unit_number",
        "unit__property__name",
    )
    list_filter = ("status", "start_date", "end_date")
    readonly_fields = ("lease_number", "status", "created_by", "created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status != Lease.Status.DRAFT:
            return tuple(field.name for field in self.model._meta.fields)
        if obj and hasattr(obj, "deposit") and obj.deposit.transactions.exists():
            return tuple(dict.fromkeys((*super().get_readonly_fields(request, obj), "security_deposit")))
        return super().get_readonly_fields(request, obj)

    def save_model(self, request, obj, form, change):
        if not change and not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(Deposit)
class DepositAdmin(admin.ModelAdmin):
    list_display = ("lease", "required_amount_display", "status_display", "created_at")
    search_fields = ("lease__lease_number", "lease__tenant__full_name", "lease__unit__property__name")
    readonly_fields = tuple(field.name for field in Deposit._meta.fields)
    fields = readonly_fields

    @admin.display(description="Required amount")
    def required_amount_display(self, obj):
        return obj.required_amount

    @admin.display(description="Status")
    def status_display(self, obj):
        return obj.get_status_display() if hasattr(obj, "get_status_display") else obj.status.replace("_", " ").title()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DepositTransaction)
class DepositTransactionAdmin(admin.ModelAdmin):
    list_display = ("deposit", "transaction_type", "amount", "recorded_by", "created_at")
    list_filter = ("transaction_type", "created_at")
    search_fields = ("deposit__lease__lease_number", "reference", "notes")
    readonly_fields = tuple(field.name for field in DepositTransaction._meta.fields)
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RentSchedule)
class RentScheduleAdmin(admin.ModelAdmin):
    list_display = (
        "lease", "period_start", "period_end", "due_date", "amount_due",
        "status_display", "is_cancelled",
    )
    search_fields = (
        "lease__lease_number", "lease__tenant__full_name",
        "lease__unit__unit_number", "lease__unit__property__name",
    )
    list_filter = ("is_cancelled", "due_date")
    readonly_fields = tuple(field.name for field in RentSchedule._meta.fields)
    fields = readonly_fields

    @admin.display(description="Status")
    def status_display(self, obj):
        return obj.status.replace("_", " ").title()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RentPayment)
class RentPaymentAdmin(admin.ModelAdmin):
    list_display = ("schedule", "payment_date", "amount", "reference", "recorded_by", "created_at")
    list_filter = ("payment_date", "created_at")
    search_fields = ("schedule__lease__lease_number", "reference", "schedule__lease__tenant__full_name")
    readonly_fields = tuple(field.name for field in RentPayment._meta.fields)
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "lease_number", "tenant_name", "issued_date", "due_date", "original_amount", "status_display")
    search_fields = ("invoice_number", "lease_number", "tenant_name", "property_name", "unit_number")
    list_filter = ("issued_date", "due_date")
    readonly_fields = tuple(field.name for field in Invoice._meta.fields)
    fields = readonly_fields

    @admin.display(description="Current status")
    def status_display(self, obj):
        return obj.status.replace("_", " ").title()

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("properties.view_invoice")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Receipt)
class ReceiptAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "invoice_number", "lease_number", "tenant_name", "payment_date", "payment_amount", "recorded_by_name")
    search_fields = ("receipt_number", "invoice_number", "lease_number", "tenant_name", "payment_reference")
    list_filter = ("payment_date", "issued_date")
    readonly_fields = tuple(field.name for field in Receipt._meta.fields)
    fields = readonly_fields

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("properties.view_receipt")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MaintenanceRequest)
class MaintenanceRequestAdmin(admin.ModelAdmin):
    list_display = (
        "request_number", "title", "unit", "property_display", "category",
        "priority", "status", "assigned_to", "created_at",
    )
    search_fields = (
        "request_number", "title", "description", "unit__unit_number",
        "unit__property__name", "lease__tenant__full_name",
    )
    list_filter = ("category", "priority", "status", "created_at")
    readonly_fields = tuple(field.name for field in MaintenanceRequest._meta.fields)
    fields = readonly_fields

    @admin.display(description="Property")
    def property_display(self, obj):
        return obj.unit.property.name

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm("properties.view_maintenancerequest")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MaintenanceUpdate)
class MaintenanceUpdateAdmin(admin.ModelAdmin):
    list_display = (
        "request", "previous_status", "new_status", "updated_by", "created_at",
    )
    search_fields = (
        "request__request_number", "request__title", "comment", "updated_by__username",
    )
    list_filter = ("previous_status", "new_status", "created_at")
    readonly_fields = tuple(field.name for field in MaintenanceUpdate._meta.fields)
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm("properties.view_maintenanceupdate")

    def has_delete_permission(self, request, obj=None):
        return False

from rest_framework.permissions import BasePermission


class PropertyPermission(BasePermission):

    def has_permission(self, request, view):
        user = request.user

        if not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        if view.action == "create":
            return "Owner" in roles

        return bool(
            roles.intersection(
                {"Owner", "Property Manager"}
            )
        )

    def has_object_permission(self, request, view, obj):
        user = request.user

        if user.is_superuser:
            return True

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        return (
            ("Owner" in roles and obj.owner_id == user.id)
            or
            (
                "Property Manager" in roles
                and obj.manager_id == user.id
            )
        )

class UnitPermission(BasePermission):

    def has_permission(self, request, view):
        user = request.user

        if not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        return user.groups.filter(
            name__in=["Owner", "Property Manager"]
        ).exists()

    def has_object_permission(self, request, view, obj):
        user = request.user

        if user.is_superuser:
            return True

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        return (
            (
                "Owner" in roles
                and obj.property.owner_id == user.id
            )
            or
            (
                "Property Manager" in roles
                and obj.property.manager_id == user.id
            )
        )
class ListingPermission(BasePermission):

    def has_permission(self, request, view):
        user = request.user

        if not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        return user.groups.filter(
            name__in=["Owner", "Property Manager"]
        ).exists()

    def has_object_permission(self, request, view, obj):
        user = request.user

        if user.is_superuser:
            return True

        property = obj.unit.property

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        return (
            ("Owner" in roles and property.owner_id == user.id)
            or
            (
                "Property Manager" in roles
                and property.manager_id == user.id
            )
        ) 


class AvailableListingPermission(BasePermission):
    """Expose advertised inventory only to authenticated tenant accounts."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.groups.filter(name="Tenant").exists()
            and request.method in {"GET", "HEAD", "OPTIONS"}
        )

class ApplicantPermission(BasePermission):

    def has_permission(self, request, view):
        user = request.user

        if not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        return user.groups.filter(
            name__in=[
                "Owner",
                "Property Manager",
                "Tenant"
            ]
        ).exists()

    def has_object_permission(self, request, view, obj):
        user = request.user

        if user.is_superuser:
            return True

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        property = obj.listing.unit.property

        manager = (
            ("Owner" in roles and property.owner_id == user.id)
            or (
                "Property Manager" in roles
                and property.manager_id == user.id
            )
        )

        if manager:
            return True

        if view.action in ["retrieve", "update", "partial_update"]:
            return (
                "Tenant" in roles
                and obj.user_id == user.id
            )

        return False           


class TenantPermission(BasePermission):
    """Limit tenant data to property managers and the linked tenant."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True

        roles = set(user.groups.values_list("name", flat=True))
        action = getattr(view, "action", None)
        if action == "from_application":
            return bool(roles.intersection({"Owner", "Property Manager"}))
        if action == "set_status":
            return bool(roles.intersection({"Owner", "Property Manager"}))
        return bool(roles.intersection({"Owner", "Property Manager", "Tenant"}))

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        property = obj.application.listing.unit.property
        manager = (
            ("Owner" in roles and property.owner_id == user.id)
            or ("Property Manager" in roles and property.manager_id == user.id)
        )
        if manager:
            return True
        return (
            getattr(view, "action", None) == "retrieve"
            and "Tenant" in roles
            and obj.user_id == user.id
        )


class LeasePermission(BasePermission):
    """Scope lease operations to managed properties or the linked tenant."""

    management_actions = {
        "create", "update", "partial_update", "activate", "terminate"
    }

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True

        roles = set(user.groups.values_list("name", flat=True))
        if getattr(view, "action", None) in self.management_actions:
            return bool(roles.intersection({"Owner", "Property Manager"}))
        return bool(roles.intersection({"Owner", "Property Manager", "Tenant"}))

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        property = obj.unit.property
        if (
            ("Owner" in roles and property.owner_id == user.id)
            or ("Property Manager" in roles and property.manager_id == user.id)
        ):
            return True
        return (
            getattr(view, "action", None) == "retrieve"
            and "Tenant" in roles
            and obj.tenant.user_id == user.id
        )


class DepositPermission(BasePermission):
    """Apply the lease property scope to deposit and transaction history."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            return bool(roles.intersection({"Owner", "Property Manager"}))
        return bool(roles.intersection({"Owner", "Property Manager", "Tenant"}))

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        lease = obj.lease if hasattr(obj, "lease") else obj.deposit.lease
        prop = lease.unit.property
        if (("Owner" in roles and prop.owner_id == user.id)
                or ("Property Manager" in roles and prop.manager_id == user.id)):
            return True
        return (
            request.method in {"GET", "HEAD"}
            and getattr(view, "action", None) in {"retrieve", "transactions"}
            and "Tenant" in roles and lease.tenant.user_id == user.id
        )


class RentSchedulePermission(BasePermission):
    """Scope rent obligations to assigned property managers or the tenant."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            return bool(roles.intersection({"Owner", "Property Manager"}))
        return bool(roles.intersection({"Owner", "Property Manager", "Tenant"}))

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        schedule = obj.schedule if hasattr(obj, "schedule") else obj
        lease = schedule.lease
        property_obj = lease.unit.property
        if (
            ("Owner" in roles and property_obj.owner_id == user.id)
            or ("Property Manager" in roles and property_obj.manager_id == user.id)
        ):
            return True
        return (
            request.method in {"GET", "HEAD"}
            and getattr(view, "action", None) in {"retrieve", "payments"}
            and "Tenant" in roles
            and lease.tenant.user_id == user.id
        )


class FinancialDocumentPermission(BasePermission):
    """Limit invoices and receipts to their property's managers or linked tenant."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        return request.method in {"GET", "HEAD", "OPTIONS"} and bool(
            roles.intersection({"Owner", "Property Manager", "Tenant"})
        )

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        if hasattr(obj, "rent_schedule"):
            schedule = obj.rent_schedule
        else:
            schedule = obj.invoice.rent_schedule
        lease = schedule.lease
        property_obj = lease.unit.property
        if (
            ("Owner" in roles and property_obj.owner_id == user.id)
            or ("Property Manager" in roles and property_obj.manager_id == user.id)
        ):
            return True
        return (
            request.method in {"GET", "HEAD"}
            and getattr(view, "action", None) in {"retrieve", "pdf"}
            and "Tenant" in roles
            and lease.tenant.user_id == user.id
        )


class MaintenanceRequestPermission(BasePermission):
    """Scope maintenance records to the unit's authorized property or tenant lease."""

    management_roles = {"Owner", "Property Manager"}
    all_roles = management_roles | {"Tenant"}

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        action = getattr(view, "action", None)
        if action in {"list", "retrieve", "history", "create"}:
            return bool(roles.intersection(self.all_roles))
        if action == "eligible_assignees":
            return bool(roles.intersection(self.management_roles))
        return bool(roles.intersection(self.management_roles))

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        property_obj = obj.unit.property
        if (
            ("Owner" in roles and property_obj.owner_id == user.pk)
            or ("Property Manager" in roles and property_obj.manager_id == user.pk)
        ):
            return True
        return (
            request.method in {"GET", "HEAD"}
            and getattr(view, "action", None) in {"retrieve", "history"}
            and "Tenant" in roles
            and obj.lease_id is not None
            and obj.lease.tenant.user_id == user.pk
        )


class AvailabilityPermission(BasePermission):
    """Availability exposes unit data only to authenticated property managers."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return request.method in {"GET", "HEAD", "OPTIONS"}
        roles = set(user.groups.values_list("name", flat=True))
        return request.method in {"GET", "HEAD", "OPTIONS"} and bool(
            roles.intersection({"Owner", "Property Manager"})
        )


class RenewalAlertPermission(BasePermission):
    """Allow management roles to view alerts scoped to their properties."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return request.method in {"GET", "HEAD", "OPTIONS"}
        roles = set(user.groups.values_list("name", flat=True))
        return request.method in {"GET", "HEAD", "OPTIONS"} and bool(
            roles.intersection({"Owner", "Property Manager"})
        )


class OccupancyReportPermission(BasePermission):
    """Allow management users to read occupancy reports within their scope."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return request.method in {"GET", "HEAD", "OPTIONS"}
        roles = set(user.groups.values_list("name", flat=True))
        return request.method in {"GET", "HEAD", "OPTIONS"} and bool(
            roles.intersection({"Owner", "Property Manager"})
        )

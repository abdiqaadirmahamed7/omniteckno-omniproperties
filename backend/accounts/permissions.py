from rest_framework.permissions import BasePermission


class HasRole(BasePermission):
    message = "You do not have permission to perform this action."

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        allowed_roles = getattr(view, "allowed_roles", [])

        return user.groups.filter(
            name__in=allowed_roles
        ).exists()
from rest_framework.permissions import BasePermission


class IsEventOwnerOrAdmin(BasePermission):
    message = "You can only manage your own events."

    def has_object_permission(self, request, view, obj):
        return obj.organizer_id == request.user.id or request.user.is_platform_admin

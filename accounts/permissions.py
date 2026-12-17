from rest_framework.permissions import BasePermission


class IsOrganizer(BasePermission):
    message = "Only organizers can do this."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.is_organizer)


class IsBuyer(BasePermission):
    message = "Only buyers can book seats."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.is_buyer)

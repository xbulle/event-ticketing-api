from django.contrib import admin

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "seat", "status", "expires_at", "created_at")
    list_filter = ("status",)
    search_fields = ("user__username", "seat__event__title")
    list_select_related = ("user", "seat__event")

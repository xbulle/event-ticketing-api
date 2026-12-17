from django.contrib import admin

from .models import Booking, Ticket


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "seat", "status", "expires_at", "created_at")
    list_filter = ("status",)
    search_fields = ("user__username", "seat__event__title")
    list_select_related = ("user", "seat__event")


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("code", "booking", "issued_at", "emailed_at")
    search_fields = ("code",)
    list_select_related = ("booking__user", "booking__seat__event")

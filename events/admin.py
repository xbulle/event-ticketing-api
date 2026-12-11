from django.contrib import admin

from .models import Event, Seat


class SeatInline(admin.TabularInline):
    model = Seat
    extra = 0


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "organizer", "venue", "starts_at", "is_published")
    list_filter = ("is_published",)
    search_fields = ("title", "venue")
    inlines = [SeatInline]


@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ("event", "section", "row", "number", "price")
    list_filter = ("event",)
    search_fields = ("section", "row")

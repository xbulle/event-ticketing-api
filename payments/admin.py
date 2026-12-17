from django.contrib import admin

from .models import Payment, WebhookEvent


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("reference", "booking", "amount", "status", "gateway_txn_id", "created_at")
    list_filter = ("status",)
    search_fields = ("reference", "gateway_txn_id")


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "received_at")
    search_fields = ("event_id",)

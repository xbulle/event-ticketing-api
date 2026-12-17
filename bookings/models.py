from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from events.models import Seat


class BookingQuerySet(models.QuerySet):
    def active(self):
        return self.filter(
            Q(status=Booking.Status.CONFIRMED)
            | Q(status=Booking.Status.HELD, expires_at__gt=timezone.now())
        )

    def stale_holds(self):
        return self.filter(status=Booking.Status.HELD, expires_at__lte=timezone.now())


class Booking(models.Model):
    class Status(models.TextChoices):
        HELD = "held", "Held"
        CONFIRMED = "confirmed", "Confirmed"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    seat = models.ForeignKey(Seat, on_delete=models.PROTECT, related_name="bookings")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.HELD)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = BookingQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["seat"],
                condition=Q(status__in=["held", "confirmed"]),
                name="one_active_booking_per_seat",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "expires_at"], name="booking_status_expiry_idx"),
        ]

    def __str__(self):
        return f"{self.user} - {self.seat} ({self.status})"

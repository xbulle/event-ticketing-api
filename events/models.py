from django.conf import settings
from django.db import models


class Event(models.Model):
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="events",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    venue = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at"]

    def __str__(self):
        return self.title


class Seat(models.Model):
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="seats",
    )

    section = models.CharField(max_length=50)
    row = models.CharField(max_length=10)
    number = models.PositiveSmallIntegerField()
    price = models.DecimalField(decimal_places=2, max_digits=10)

    class Meta:
        ordering = ["event", "section", "row", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "section", "row", "number"],
                name="unique_seat_per_event",
            )
        ]

    def __str__(self):
        return f"{self.section} {self.row}-{self.number}"
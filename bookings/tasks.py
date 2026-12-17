from celery import shared_task
from django.utils import timezone

from .models import Booking


@shared_task
def expire_hold(booking_id):
    return Booking.objects.filter(pk=booking_id).stale_holds().update(
        status=Booking.Status.EXPIRED, updated_at=timezone.now()
    )


@shared_task
def release_expired_holds():
    return Booking.objects.stale_holds().update(
        status=Booking.Status.EXPIRED, updated_at=timezone.now()
    )

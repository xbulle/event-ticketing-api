from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from events.models import Seat

from .models import Booking
from .tasks import expire_hold


class BookingError(Exception):
    pass


class SeatUnavailable(BookingError):
    pass


class BookingNotFound(BookingError):
    pass


def hold_seat(user, seat_id):
    try:
        with transaction.atomic():
            try:
                seat = (
                    Seat.objects.select_for_update(of=("self",))
                    .select_related("event")
                    .get(pk=seat_id)
                )
            except Seat.DoesNotExist:
                raise BookingError("Seat not found.")

            now = timezone.now()
            if not seat.event.is_published or seat.event.starts_at <= now:
                raise BookingError("This event is not open for booking.")

            Booking.objects.filter(seat=seat).stale_holds().update(
                status=Booking.Status.EXPIRED, updated_at=now
            )
            if Booking.objects.filter(
                seat=seat, status__in=[Booking.Status.HELD, Booking.Status.CONFIRMED]
            ).exists():
                raise SeatUnavailable("This seat is already taken.")

            booking = Booking.objects.create(
                user=user,
                seat=seat,
                expires_at=now + timedelta(minutes=settings.SEAT_HOLD_MINUTES),
            )
            transaction.on_commit(
                lambda: expire_hold.apply_async((booking.id,), eta=booking.expires_at)
            )
            return booking
    except IntegrityError:
        raise SeatUnavailable("This seat is already taken.")


def cancel_booking(user, booking_id):
    with transaction.atomic():
        try:
            booking = Booking.objects.select_for_update().get(pk=booking_id, user=user)
        except Booking.DoesNotExist:
            raise BookingNotFound("Booking not found.")
        if booking.status != Booking.Status.HELD:
            raise BookingError("Only held bookings can be cancelled.")
        booking.status = Booking.Status.CANCELLED
        booking.save(update_fields=["status", "updated_at"])
        return booking

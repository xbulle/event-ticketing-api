from celery import shared_task
from django.core.mail import EmailMessage
from django.utils import timezone

from .models import Booking, Ticket
from .tickets import render_ticket_pdf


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


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=5)
def send_ticket_email(ticket_id):
    ticket = Ticket.objects.select_related("booking__user", "booking__seat__event").get(pk=ticket_id)
    if ticket.emailed_at:
        return "already_sent"

    booking = ticket.booking
    event = booking.seat.event
    message = EmailMessage(
        subject=f"Your ticket for {event.title}",
        body=(
            f"Hi {booking.user.username},\n\n"
            f"Your booking for {event.title} is confirmed. "
            "Your ticket is attached; show the QR code at the entrance.\n"
        ),
        to=[booking.user.email],
    )
    message.attach(f"ticket-{ticket.code}.pdf", render_ticket_pdf(ticket), "application/pdf")
    message.send()

    Ticket.objects.filter(pk=ticket.pk).update(emailed_at=timezone.now())
    return "sent"

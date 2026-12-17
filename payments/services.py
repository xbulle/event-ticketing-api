import hashlib
import hmac

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from bookings.models import Booking, Ticket
from bookings.tasks import send_ticket_email

from .models import Payment, WebhookEvent


class PaymentError(Exception):
    pass


class PaymentNotFound(PaymentError):
    pass


def start_payment(user, booking_id):
    with transaction.atomic():
        try:
            booking = (
                Booking.objects.select_for_update(of=("self",))
                .select_related("seat")
                .get(pk=booking_id, user=user)
            )
        except Booking.DoesNotExist:
            raise PaymentNotFound("Booking not found.")
        if booking.status != Booking.Status.HELD or booking.expires_at <= timezone.now():
            raise PaymentError("This booking is not awaiting payment.")
        pending = booking.payments.filter(status=Payment.Status.PENDING).first()
        if pending:
            return pending, False
        return Payment.objects.create(booking=booking, amount=booking.seat.price), True


def sign_payload(body):
    secret = settings.PAYMENT_WEBHOOK_SECRET.encode()
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def is_valid_signature(body, signature):
    return hmac.compare_digest(sign_payload(body), signature or "")


def process_gateway_event(event, raw_payload):
    with transaction.atomic():
        _, created = WebhookEvent.objects.get_or_create(
            event_id=event["event_id"], defaults={"payload": raw_payload}
        )
        if not created:
            return "duplicate"

        try:
            payment = Payment.objects.select_for_update().get(reference=event["reference"])
        except Payment.DoesNotExist:
            raise PaymentNotFound("Unknown payment reference.")

        if payment.status != Payment.Status.PENDING:
            return "already_processed"

        if event["status"] != "SUCCESS" or event["amount"] != payment.amount:
            payment.status = Payment.Status.FAILED
            payment.save(update_fields=["status", "updated_at"])
            return "failed"

        booking = Booking.objects.select_for_update().get(pk=payment.booking_id)
        payment.gateway_txn_id = event["txn_id"]

        if booking.status != Booking.Status.HELD:
            payment.status = Payment.Status.REFUND_REQUIRED
            payment.save(update_fields=["status", "gateway_txn_id", "updated_at"])
            return "refund_required"

        booking.status = Booking.Status.CONFIRMED
        booking.save(update_fields=["status", "updated_at"])
        payment.status = Payment.Status.SUCCEEDED
        payment.save(update_fields=["status", "gateway_txn_id", "updated_at"])
        ticket = Ticket.objects.create(booking=booking)
        transaction.on_commit(lambda: send_ticket_email.delay(ticket.id))
        return "confirmed"

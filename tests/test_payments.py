from datetime import timedelta

import pytest
from django.utils import timezone

from bookings.models import Booking, Ticket
from payments.models import Payment, WebhookEvent

pytestmark = pytest.mark.django_db


@pytest.fixture
def held_booking(buyer, seat):
    return Booking.objects.create(user=buyer, seat=seat, expires_at=timezone.now() + timedelta(minutes=10))


@pytest.fixture
def payment(client_for, buyer, held_booking):
    response = client_for(buyer).post("/api/payments/", {"booking_id": held_booking.id}, format="json")
    return Payment.objects.get(reference=response.data["reference"])


def gateway_event(payment, **overrides):
    return {
        "event_id": "evt_1",
        "reference": str(payment.reference),
        "txn_id": "TXN123",
        "status": "SUCCESS",
        "amount": str(payment.amount),
    } | overrides


def test_starting_payment_twice_returns_the_same_pending_payment(client_for, buyer, held_booking):
    client = client_for(buyer)

    first = client.post("/api/payments/", {"booking_id": held_booking.id}, format="json")
    second = client.post("/api/payments/", {"booking_id": held_booking.id}, format="json")

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.data["reference"] == second.data["reference"]
    assert first.data["amount"] == "5000.00"
    assert "/api/mock-gateway/checkout/" in first.data["checkout_url"]


def test_cannot_pay_for_someone_elses_booking(client_for, make_user, held_booking):
    response = client_for(make_user("stranger")).post(
        "/api/payments/", {"booking_id": held_booking.id}, format="json"
    )
    assert response.status_code == 404


def test_successful_webhook_confirms_booking_and_emails_ticket(
    api_client, payment, post_gateway_event, mailoutbox, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        response = post_gateway_event(api_client, gateway_event(payment))

    assert response.status_code == 200
    assert response.data["result"] == "confirmed"
    payment.refresh_from_db()
    assert payment.status == Payment.Status.SUCCEEDED
    assert payment.booking.status == Booking.Status.CONFIRMED
    assert Ticket.objects.filter(booking=payment.booking).exists()
    assert len(mailoutbox) == 1
    assert mailoutbox[0].to == ["buyer@example.com"]
    assert mailoutbox[0].attachments[0].mimetype == "application/pdf"


def test_duplicate_webhook_is_processed_once(
    api_client, payment, post_gateway_event, mailoutbox, django_capture_on_commit_callbacks
):
    event = gateway_event(payment)

    with django_capture_on_commit_callbacks(execute=True):
        first = post_gateway_event(api_client, event)
        second = post_gateway_event(api_client, event)

    assert first.data["result"] == "confirmed"
    assert second.data["result"] == "duplicate"
    assert WebhookEvent.objects.count() == 1
    assert Ticket.objects.count() == 1
    assert len(mailoutbox) == 1


def test_new_event_for_finished_payment_changes_nothing(api_client, payment, post_gateway_event):
    post_gateway_event(api_client, gateway_event(payment))

    response = post_gateway_event(api_client, gateway_event(payment, event_id="evt_2", status="FAILED"))

    assert response.data["result"] == "already_processed"
    payment.refresh_from_db()
    assert payment.status == Payment.Status.SUCCEEDED


def test_webhook_with_bad_signature_is_rejected(api_client, payment, post_gateway_event):
    response = post_gateway_event(api_client, gateway_event(payment), signature="forged")

    assert response.status_code == 403
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING
    assert not WebhookEvent.objects.exists()


def test_webhook_signed_with_wrong_secret_is_rejected(api_client, payment, post_gateway_event):
    response = post_gateway_event(api_client, gateway_event(payment), secret="attacker")
    assert response.status_code == 403


def test_failed_payment_leaves_booking_held(api_client, payment, post_gateway_event):
    response = post_gateway_event(api_client, gateway_event(payment, status="FAILED"))

    assert response.data["result"] == "failed"
    payment.refresh_from_db()
    assert payment.status == Payment.Status.FAILED
    assert payment.booking.status == Booking.Status.HELD


def test_amount_mismatch_is_treated_as_failure(api_client, payment, post_gateway_event):
    response = post_gateway_event(api_client, gateway_event(payment, amount="1.00"))

    assert response.data["result"] == "failed"
    assert not Ticket.objects.exists()


def test_payment_after_hold_expired_needs_refund(api_client, payment, post_gateway_event):
    Booking.objects.filter(pk=payment.booking_id).update(status=Booking.Status.EXPIRED)

    response = post_gateway_event(api_client, gateway_event(payment))

    assert response.data["result"] == "refund_required"
    payment.refresh_from_db()
    assert payment.status == Payment.Status.REFUND_REQUIRED
    assert not Ticket.objects.exists()


def test_unknown_reference_returns_404(api_client, payment, post_gateway_event):
    event = gateway_event(payment, reference="00000000-0000-0000-0000-000000000000")

    assert post_gateway_event(api_client, event).status_code == 404
    assert not WebhookEvent.objects.exists()


def test_mock_gateway_delivers_callback_twice_and_booking_confirms_once(
    api_client, payment, settings, monkeypatch, post_gateway_event
):
    settings.MOCK_GATEWAY_DUPLICATE_RATE = 1
    deliveries = []

    def fake_http_post(event):
        deliveries.append(post_gateway_event(api_client, event).data["result"])
        return 200

    monkeypatch.setattr("payments.tasks.post_signed_event", fake_http_post)

    response = api_client.post(
        f"/api/mock-gateway/checkout/{payment.reference}/", {"outcome": "success"}, format="json"
    )

    assert response.status_code == 202
    assert deliveries == ["confirmed", "duplicate"]
    payment.refresh_from_db()
    assert payment.booking.status == Booking.Status.CONFIRMED

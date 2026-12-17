from datetime import timedelta

import pytest
from django.utils import timezone

from bookings.models import Booking, Ticket
from bookings.tasks import send_ticket_email

pytestmark = pytest.mark.django_db


@pytest.fixture
def confirmed_booking(buyer, seat):
    booking = Booking.objects.create(
        user=buyer,
        seat=seat,
        status=Booking.Status.CONFIRMED,
        expires_at=timezone.now() + timedelta(minutes=10),
    )
    Ticket.objects.create(booking=booking)
    return booking


def test_buyer_downloads_ticket_pdf(client_for, buyer, confirmed_booking):
    response = client_for(buyer).get(f"/api/bookings/{confirmed_booking.id}/ticket/")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_held_booking_has_no_ticket(client_for, buyer, seat):
    booking = Booking.objects.create(user=buyer, seat=seat, expires_at=timezone.now() + timedelta(minutes=10))

    assert client_for(buyer).get(f"/api/bookings/{booking.id}/ticket/").status_code == 404


def test_other_users_cannot_download_a_ticket(client_for, make_user, confirmed_booking):
    response = client_for(make_user("stranger")).get(f"/api/bookings/{confirmed_booking.id}/ticket/")
    assert response.status_code == 404


def test_ticket_email_is_sent_only_once(confirmed_booking, mailoutbox):
    ticket = confirmed_booking.ticket

    assert send_ticket_email(ticket.id) == "sent"
    assert send_ticket_email(ticket.id) == "already_sent"
    assert len(mailoutbox) == 1
    ticket.refresh_from_db()
    assert ticket.emailed_at is not None


def test_booking_shows_ticket_code_once_confirmed(client_for, buyer, confirmed_booking):
    response = client_for(buyer).get(f"/api/bookings/{confirmed_booking.id}/")
    assert response.data["ticket_code"] == str(confirmed_booking.ticket.code)

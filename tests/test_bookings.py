from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking
from bookings.tasks import expire_hold, release_expired_holds
from events.models import Seat

pytestmark = pytest.mark.django_db


def book(client, seat):
    return client.post("/api/bookings/", {"seat_id": seat.id}, format="json")


def test_buyer_holds_a_seat_for_ten_minutes(client_for, buyer, seat):
    response = book(client_for(buyer), seat)

    assert response.status_code == 201
    assert response.data["status"] == "held"
    booking = Booking.objects.get(pk=response.data["id"])
    remaining = booking.expires_at - timezone.now()
    assert timedelta(minutes=9) < remaining <= timedelta(minutes=10)


def test_second_buyer_gets_conflict(client_for, buyer, make_user, seat):
    book(client_for(buyer), seat)

    response = book(client_for(make_user("late")), seat)

    assert response.status_code == 409


def test_organizers_cannot_book(client_for, organizer, seat):
    assert book(client_for(organizer), seat).status_code == 403


def test_cannot_book_unpublished_or_past_events(client_for, buyer, make_event):
    draft = make_event(is_published=False)
    past = make_event(starts_at=timezone.now() - timedelta(days=1))
    client = client_for(buyer)

    for event in (draft, past):
        seat = Seat.objects.create(event=event, section="A", row="1", number=1, price="10.00")
        assert book(client, seat).status_code == 400


def test_buyer_cancels_their_hold_and_seat_frees_up(client_for, buyer, make_user, seat):
    booking_id = book(client_for(buyer), seat).data["id"]

    response = client_for(buyer).post(f"/api/bookings/{booking_id}/cancel/")

    assert response.status_code == 200
    assert response.data["status"] == "cancelled"
    assert book(client_for(make_user("next")), seat).status_code == 201


def test_cannot_cancel_someone_elses_booking(client_for, buyer, make_user, seat):
    booking_id = book(client_for(buyer), seat).data["id"]

    response = client_for(make_user("intruder")).post(f"/api/bookings/{booking_id}/cancel/")

    assert response.status_code == 404


def test_buyers_only_see_their_own_bookings(client_for, buyer, make_user, seat):
    book(client_for(buyer), seat)

    assert client_for(buyer).get("/api/bookings/").data["count"] == 1
    assert client_for(make_user("someone")).get("/api/bookings/").data["count"] == 0


def test_stale_hold_is_reclaimed_on_next_booking(client_for, buyer, make_user, seat):
    first = Booking.objects.create(user=buyer, seat=seat, expires_at=timezone.now() - timedelta(seconds=1))

    response = book(client_for(make_user("next")), seat)

    assert response.status_code == 201
    first.refresh_from_db()
    assert first.status == Booking.Status.EXPIRED


def test_release_expired_holds_task(buyer, make_user, seat, event):
    other_seat = Seat.objects.create(event=event, section="VIP", row="A", number=2, price="5000.00")
    stale = Booking.objects.create(user=buyer, seat=seat, expires_at=timezone.now() - timedelta(minutes=1))
    fresh = Booking.objects.create(user=make_user("b2"), seat=other_seat, expires_at=timezone.now() + timedelta(minutes=5))

    assert release_expired_holds() == 1

    stale.refresh_from_db()
    fresh.refresh_from_db()
    assert stale.status == Booking.Status.EXPIRED
    assert fresh.status == Booking.Status.HELD


def test_expire_hold_never_touches_confirmed_bookings(buyer, seat):
    booking = Booking.objects.create(
        user=buyer,
        seat=seat,
        status=Booking.Status.CONFIRMED,
        expires_at=timezone.now() - timedelta(minutes=1),
    )

    assert expire_hold(booking.id) == 0
    booking.refresh_from_db()
    assert booking.status == Booking.Status.CONFIRMED


def test_database_rejects_two_active_bookings_for_one_seat(buyer, make_user, seat):
    expires = timezone.now() + timedelta(minutes=5)
    Booking.objects.create(user=buyer, seat=seat, expires_at=expires)

    with pytest.raises(IntegrityError), transaction.atomic():
        Booking.objects.create(user=make_user("b2"), seat=seat, expires_at=expires)


def test_booking_is_rate_limited(client_for, buyer, event):
    client = client_for(buyer)
    seats = [
        Seat.objects.create(event=event, section="GA", row="1", number=n, price="100.00")
        for n in range(1, 12)
    ]

    statuses = [book(client, seat).status_code for seat in seats]

    assert statuses[:10] == [201] * 10
    assert statuses[10] == 429


def test_unauthenticated_users_cannot_book(api_client, seat):
    assert book(api_client, seat).status_code == 401


def test_platform_admin_role_cannot_book(client_for, make_user, seat):
    admin = make_user("moderator", User.Role.ADMIN)
    assert book(client_for(admin), seat).status_code == 403

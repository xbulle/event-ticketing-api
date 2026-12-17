from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking
from events.models import Event, Seat

pytestmark = pytest.mark.django_db


def future():
    return (timezone.now() + timedelta(days=10)).isoformat()


def test_buyer_cannot_create_event(client_for, buyer):
    response = client_for(buyer).post(
        "/api/events/", {"title": "Gig", "venue": "Hall", "starts_at": future()}, format="json"
    )
    assert response.status_code == 403


def test_organizer_creates_event_as_themselves(client_for, organizer):
    response = client_for(organizer).post(
        "/api/events/", {"title": "Gig", "venue": "Hall", "starts_at": future()}, format="json"
    )

    assert response.status_code == 201
    assert response.data["organizer"] == "organizer"
    assert response.data["is_published"] is False


def test_event_must_start_in_the_future(client_for, organizer):
    response = client_for(organizer).post(
        "/api/events/",
        {"title": "Gig", "venue": "Hall", "starts_at": "2020-01-01T00:00:00Z"},
        format="json",
    )
    assert response.status_code == 400


def test_drafts_are_only_visible_to_their_organizer(api_client, client_for, organizer, make_user, make_event):
    draft = make_event(title="Secret Draft", is_published=False)
    other = make_user("other", User.Role.ORGANIZER)

    assert api_client.get("/api/events/").data["count"] == 0
    assert api_client.get(f"/api/events/{draft.id}/").status_code == 404
    assert client_for(other).get(f"/api/events/{draft.id}/").status_code == 404
    assert client_for(organizer).get(f"/api/events/{draft.id}/").status_code == 200
    assert client_for(organizer).get("/api/events/mine/").data["count"] == 1


def test_only_the_owner_can_edit_an_event(client_for, make_user, event):
    other = make_user("other", User.Role.ORGANIZER)

    response = client_for(other).patch(f"/api/events/{event.id}/", {"title": "Hijacked"}, format="json")

    assert response.status_code == 403
    event.refresh_from_db()
    assert event.title == "Coke Studio Live"


def test_platform_admin_can_edit_any_event(client_for, make_user, event):
    admin = make_user("moderator", User.Role.ADMIN)

    response = client_for(admin).patch(f"/api/events/{event.id}/", {"is_published": False}, format="json")

    assert response.status_code == 200


def test_owner_adds_seats_in_bulk_and_duplicates_are_rejected(client_for, organizer, event):
    seats = [{"section": "VIP", "row": "A", "number": n, "price": "5000.00"} for n in (1, 2, 3)]
    client = client_for(organizer)

    created = client.post(f"/api/events/{event.id}/seats/", seats, format="json")
    duplicate = client.post(f"/api/events/{event.id}/seats/", seats[0], format="json")

    assert created.status_code == 201
    assert len(created.data) == 3
    assert duplicate.status_code == 400
    assert Seat.objects.filter(event=event).count() == 3


def test_other_organizer_cannot_add_seats(client_for, make_user, event):
    other = make_user("other", User.Role.ORGANIZER)

    response = client_for(other).post(
        f"/api/events/{event.id}/seats/",
        {"section": "VIP", "row": "A", "number": 9, "price": "1.00"},
        format="json",
    )
    assert response.status_code == 403


def test_seat_list_shows_availability(api_client, client_for, buyer, seat):
    assert api_client.get(f"/api/events/{seat.event_id}/seats/").data[0]["is_available"] is True

    client_for(buyer).post("/api/bookings/", {"seat_id": seat.id}, format="json")

    assert api_client.get(f"/api/events/{seat.event_id}/seats/").data[0]["is_available"] is False


def test_event_with_bookings_cannot_be_deleted(client_for, organizer, buyer, seat):
    Booking.objects.create(user=buyer, seat=seat, expires_at=timezone.now() + timedelta(minutes=5))

    response = client_for(organizer).delete(f"/api/events/{seat.event_id}/")

    assert response.status_code == 409
    assert Event.objects.filter(pk=seat.event_id).exists()


def test_event_without_bookings_is_deleted_with_its_seats(client_for, organizer, seat):
    response = client_for(organizer).delete(f"/api/events/{seat.event_id}/")

    assert response.status_code == 204
    assert not Seat.objects.filter(pk=seat.pk).exists()


def test_event_list_is_served_from_cache(api_client, event, django_assert_num_queries):
    api_client.get("/api/events/")

    with django_assert_num_queries(0):
        response = api_client.get("/api/events/")

    assert response.data["results"][0]["title"] == "Coke Studio Live"


def test_editing_an_event_clears_the_list_cache(
    api_client, client_for, organizer, event, django_capture_on_commit_callbacks
):
    api_client.get("/api/events/")

    with django_capture_on_commit_callbacks(execute=True):
        client_for(organizer).patch(f"/api/events/{event.id}/", {"title": "Renamed"}, format="json")

    assert api_client.get("/api/events/").data["results"][0]["title"] == "Renamed"

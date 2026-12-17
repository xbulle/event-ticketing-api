import threading

import pytest
from django.db import connection
from rest_framework.test import APIClient

from bookings.models import Booking

BUYERS = 50


@pytest.mark.django_db(transaction=True)
def test_fifty_simultaneous_bookings_for_one_seat(make_user, seat):
    buyers = [make_user(f"buyer{i}") for i in range(BUYERS)]
    start_line = threading.Barrier(BUYERS)
    statuses = []
    lock = threading.Lock()

    def attempt(user):
        client = APIClient()
        client.force_authenticate(user)
        try:
            start_line.wait()
            response = client.post("/api/bookings/", {"seat_id": seat.id}, format="json")
            with lock:
                statuses.append(response.status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt, args=(user,)) for user in buyers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(statuses) == BUYERS
    assert statuses.count(201) == 1
    assert statuses.count(409) == BUYERS - 1
    assert Booking.objects.filter(seat=seat).count() == 1

import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from config.celery import app as celery_app
from events.models import Event, Seat

WEBHOOK_SECRET = "test-secret"
PASSWORD = "Sup3r-secret-pw"


@pytest.fixture(autouse=True)
def test_settings(settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.PAYMENT_WEBHOOK_SECRET = WEBHOOK_SECRET
    settings.MOCK_GATEWAY_DUPLICATE_RATE = 0
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def make_user(db):
    def make(username, role=User.Role.BUYER):
        return User.objects.create_user(username, f"{username}@example.com", PASSWORD, role=role)

    return make


@pytest.fixture
def organizer(make_user):
    return make_user("organizer", User.Role.ORGANIZER)


@pytest.fixture
def buyer(make_user):
    return make_user("buyer")


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def client_for():
    def make(user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    return make


@pytest.fixture
def make_event(organizer):
    def make(**overrides):
        fields = {
            "organizer": organizer,
            "title": "Coke Studio Live",
            "venue": "Expo Centre, Karachi",
            "starts_at": timezone.now() + timedelta(days=7),
            "is_published": True,
        } | overrides
        return Event.objects.create(**fields)

    return make


@pytest.fixture
def event(make_event):
    return make_event()


@pytest.fixture
def seat(event):
    return Seat.objects.create(event=event, section="VIP", row="A", number=1, price=Decimal("5000.00"))


@pytest.fixture
def post_gateway_event():
    def post(client, event, secret=WEBHOOK_SECRET, signature=None):
        body = json.dumps(event).encode()
        if signature is None:
            signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return client.post(
            "/api/webhooks/payment-gateway/",
            body,
            content_type="application/json",
            HTTP_X_GATEWAY_SIGNATURE=signature,
        )

    return post

import pytest

from accounts.models import User

from .conftest import PASSWORD

pytestmark = pytest.mark.django_db


def register(client, **overrides):
    data = {"username": "ali", "email": "ali@example.com", "password": PASSWORD} | overrides
    return client.post("/api/auth/register/", data, format="json")


def test_register_creates_buyer_with_hashed_password(api_client):
    response = register(api_client)

    assert response.status_code == 201
    assert "password" not in response.data
    user = User.objects.get(username="ali")
    assert user.role == User.Role.BUYER
    assert user.password != PASSWORD
    assert user.check_password(PASSWORD)


def test_register_as_organizer(api_client):
    response = register(api_client, role="organizer")

    assert response.status_code == 201
    assert response.data["role"] == "organizer"


def test_cannot_register_as_admin(api_client):
    response = register(api_client, role="admin")

    assert response.status_code == 400
    assert not User.objects.filter(username="ali").exists()


def test_weak_password_is_rejected(api_client):
    response = register(api_client, password="123")

    assert response.status_code == 400
    assert "password" in response.data


def test_login_returns_tokens_that_identify_the_user(api_client, buyer):
    response = api_client.post(
        "/api/auth/login/", {"username": "buyer", "password": PASSWORD}, format="json"
    )
    assert response.status_code == 200
    assert {"access", "refresh"} <= response.data.keys()

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    me = api_client.get("/api/auth/me/")
    assert me.status_code == 200
    assert me.data["username"] == "buyer"


def test_me_requires_authentication(api_client):
    assert api_client.get("/api/auth/me/").status_code == 401


def test_login_is_rate_limited(api_client, buyer):
    statuses = [
        api_client.post(
            "/api/auth/login/", {"username": "buyer", "password": "wrong"}, format="json"
        ).status_code
        for _ in range(11)
    ]

    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429

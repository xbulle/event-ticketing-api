from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import GatewayWebhookView, MockGatewayCheckoutView, PaymentViewSet

router = DefaultRouter()
router.register("payments", PaymentViewSet, basename="payment")

urlpatterns = [
    path("webhooks/payment-gateway/", GatewayWebhookView.as_view(), name="payment-webhook"),
    path(
        "mock-gateway/checkout/<uuid:reference>/",
        MockGatewayCheckoutView.as_view(),
        name="mock-gateway-checkout",
    ),
    *router.urls,
]

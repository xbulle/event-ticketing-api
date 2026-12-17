from django.urls import reverse
from rest_framework import serializers

from .models import Payment


class PaymentCreateSerializer(serializers.Serializer):
    booking_id = serializers.IntegerField()


class PaymentSerializer(serializers.ModelSerializer):
    checkout_url = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = ["id", "booking", "amount", "reference", "status", "checkout_url", "created_at"]

    def get_checkout_url(self, payment) -> str | None:
        if payment.status != Payment.Status.PENDING:
            return None
        path = reverse("mock-gateway-checkout", args=[payment.reference])
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path


class GatewayEventSerializer(serializers.Serializer):
    event_id = serializers.CharField(max_length=100)
    reference = serializers.UUIDField()
    txn_id = serializers.CharField(max_length=100)
    status = serializers.ChoiceField(choices=["SUCCESS", "FAILED"])
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)


class MockCheckoutSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["success", "failure"], default="success")

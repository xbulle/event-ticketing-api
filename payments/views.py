import json

from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from .mock_gateway import build_gateway_event
from .models import Payment
from .serializers import (
    GatewayEventSerializer,
    MockCheckoutSerializer,
    PaymentCreateSerializer,
    PaymentSerializer,
)
from .services import (
    PaymentError,
    PaymentNotFound,
    is_valid_signature,
    process_gateway_event,
    start_payment,
)
from .tasks import deliver_gateway_event


class PaymentViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Payment.objects.none()
        return Payment.objects.filter(booking__user=self.request.user)

    @extend_schema(
        request=PaymentCreateSerializer,
        responses={201: PaymentSerializer, 200: PaymentSerializer},
    )
    def create(self, request, *args, **kwargs):
        data = PaymentCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            payment, created = start_payment(request.user, data.validated_data["booking_id"])
        except PaymentNotFound as error:
            return Response({"detail": str(error)}, status=status.HTTP_404_NOT_FOUND)
        except PaymentError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        serializer = self.get_serializer(payment)
        return Response(
            serializer.data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )


class GatewayWebhookView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["webhooks"],
        request=GatewayEventSerializer,
        responses={200: OpenApiTypes.OBJECT},
        parameters=[
            OpenApiParameter(
                "X-Gateway-Signature",
                location=OpenApiParameter.HEADER,
                required=True,
                description="HMAC-SHA256 of the raw body, signed with the shared secret.",
            )
        ],
    )
    def post(self, request):
        body = request.body
        if not is_valid_signature(body, request.headers.get("X-Gateway-Signature")):
            return Response({"detail": "Invalid signature."}, status=status.HTTP_403_FORBIDDEN)
        try:
            raw_payload = json.loads(body)
        except ValueError:
            return Response({"detail": "Body must be JSON."}, status=status.HTTP_400_BAD_REQUEST)
        event = GatewayEventSerializer(data=raw_payload)
        event.is_valid(raise_exception=True)
        try:
            result = process_gateway_event(event.validated_data, raw_payload)
        except PaymentNotFound as error:
            return Response({"detail": str(error)}, status=status.HTTP_404_NOT_FOUND)
        return Response({"result": result})


class MockGatewayCheckoutView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["mock-gateway"],
        request=MockCheckoutSerializer,
        responses={202: OpenApiTypes.OBJECT},
    )
    def post(self, request, reference):
        payment = get_object_or_404(Payment, reference=reference)
        choice = MockCheckoutSerializer(data=request.data)
        choice.is_valid(raise_exception=True)
        event = build_gateway_event(payment, choice.validated_data["outcome"])
        deliver_gateway_event.delay(event)
        return Response(
            {"detail": "Payment submitted. The gateway will notify the merchant.", "event_id": event["event_id"]},
            status=status.HTTP_202_ACCEPTED,
        )

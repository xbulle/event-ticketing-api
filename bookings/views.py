from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.permissions import IsBuyer

from .models import Booking
from .serializers import BookingCreateSerializer, BookingSerializer
from .services import BookingError, BookingNotFound, SeatUnavailable, cancel_booking, hold_seat
from .tickets import render_ticket_pdf


class BookingViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = BookingSerializer
    throttle_scope = "bookings"

    def get_throttles(self):
        if self.action == "create":
            return [ScopedRateThrottle()]
        return []

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Booking.objects.none()
        return Booking.objects.filter(user=self.request.user).select_related(
            "seat__event", "ticket"
        )

    def get_permissions(self):
        if self.action == "create":
            return [IsBuyer()]
        return [permissions.IsAuthenticated()]

    @extend_schema(request=BookingCreateSerializer, responses={201: BookingSerializer})
    def create(self, request, *args, **kwargs):
        data = BookingCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            booking = hold_seat(request.user, data.validated_data["seat_id"])
        except SeatUnavailable as error:
            return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)
        except BookingError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(BookingSerializer(booking).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=BookingSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        try:
            booking = cancel_booking(request.user, pk)
        except BookingNotFound as error:
            return Response({"detail": str(error)}, status=status.HTTP_404_NOT_FOUND)
        except BookingError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(BookingSerializer(booking).data)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True)
    def ticket(self, request, pk=None):
        booking = self.get_object()
        ticket = getattr(booking, "ticket", None)
        if booking.status != Booking.Status.CONFIRMED or ticket is None:
            raise NotFound("This booking has no ticket yet.")
        return HttpResponse(
            render_ticket_pdf(ticket),
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="ticket-{ticket.code}.pdf"'},
        )

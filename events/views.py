from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.db.models.deletion import ProtectedError
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response

from accounts.permissions import IsOrganizer
from bookings.models import Booking

from .cache import list_cache_key
from .models import Event, Seat
from .permissions import IsEventOwnerOrAdmin
from .serializers import EventSerializer, SeatSerializer


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state of this resource."


class EventViewSet(viewsets.ModelViewSet):
    serializer_class = EventSerializer

    def get_queryset(self):
        events = Event.objects.select_related("organizer")
        user = self.request.user
        if self.action == "list" or not user.is_authenticated:
            return events.filter(is_published=True)
        if self.action == "mine":
            return events.filter(organizer=user)
        if user.is_platform_admin:
            return events
        return events.filter(Q(is_published=True) | Q(organizer=user))

    def get_permissions(self):
        if self.action in ("create", "mine"):
            return [IsOrganizer()]
        if self.action in ("update", "partial_update", "destroy"):
            return [permissions.IsAuthenticated(), IsEventOwnerOrAdmin()]
        if self.action == "seats" and self.request.method == "POST":
            return [permissions.IsAuthenticated(), IsEventOwnerOrAdmin()]
        return [permissions.AllowAny()]

    def list(self, request, *args, **kwargs):
        key = list_cache_key(request.build_absolute_uri())
        data = cache.get(key)
        if data is None:
            data = super().list(request, *args, **kwargs).data
            cache.set(key, data, settings.EVENT_LIST_CACHE_SECONDS)
        return Response(data)

    def perform_create(self, serializer):
        serializer.save(organizer=self.request.user)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise Conflict("This event has bookings and cannot be deleted. Unpublish it instead.")

    @extend_schema(responses=EventSerializer(many=True))
    @action(detail=False)
    def mine(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @extend_schema(methods=["GET"], responses=SeatSerializer(many=True))
    @extend_schema(
        methods=["POST"],
        request=SeatSerializer(many=True),
        responses={201: SeatSerializer(many=True)},
    )
    @action(detail=True, methods=["get", "post"])
    def seats(self, request, pk=None):
        event = self.get_object()
        if request.method == "POST":
            return self._create_seats(request, event)
        taken = Booking.objects.active().filter(seat=OuterRef("pk"))
        seats = Seat.objects.filter(event=event).annotate(is_available=~Exists(taken))
        return Response(SeatSerializer(seats, many=True).data)

    def _create_seats(self, request, event):
        serializer = SeatSerializer(data=request.data, many=isinstance(request.data, list))
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                serializer.save(event=event)
        except IntegrityError:
            raise ValidationError("One or more of these seats already exist for this event.")
        return Response(serializer.data, status=status.HTTP_201_CREATED)

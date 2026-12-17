from rest_framework import serializers

from events.models import Seat

from .models import Booking


class BookingCreateSerializer(serializers.Serializer):
    seat_id = serializers.IntegerField()


class BookedSeatSerializer(serializers.ModelSerializer):
    event_id = serializers.IntegerField(source="event.id", read_only=True)
    event_title = serializers.CharField(source="event.title", read_only=True)
    event_starts_at = serializers.DateTimeField(source="event.starts_at", read_only=True)

    class Meta:
        model = Seat
        fields = ["id", "event_id", "event_title", "event_starts_at", "section", "row", "number", "price"]


class BookingSerializer(serializers.ModelSerializer):
    seat = BookedSeatSerializer(read_only=True)
    ticket_code = serializers.UUIDField(source="ticket.code", read_only=True, default=None)

    class Meta:
        model = Booking
        fields = ["id", "status", "seat", "expires_at", "ticket_code", "created_at"]

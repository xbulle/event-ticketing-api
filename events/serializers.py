from django.utils import timezone
from rest_framework import serializers

from .models import Event, Seat


class EventSerializer(serializers.ModelSerializer):
    organizer = serializers.CharField(source="organizer.username", read_only=True)

    class Meta:
        model = Event
        fields = ["id", "title", "description", "venue", "starts_at", "is_published", "organizer"]

    def validate_starts_at(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError("The event must start in the future.")
        return value


class SeatSerializer(serializers.ModelSerializer):
    is_available = serializers.BooleanField(read_only=True, default=True)

    class Meta:
        model = Seat
        fields = ["id", "section", "row", "number", "price", "is_available"]

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price cannot be negative.")
        return value

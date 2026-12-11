from rest_framework import serializers

from .models import Event


class EventSerializer(serializers.ModelSerializer):
    organizer = serializers.CharField(source="organizer.username", read_only=True)

    class Meta:
        model = Event
        fields = ["id", "title", "description", "venue", "starts_at", "organizer"]

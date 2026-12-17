from urllib.error import URLError

from celery import shared_task

from .mock_gateway import delivery_count, post_signed_event


@shared_task(autoretry_for=(URLError,), retry_backoff=True, max_retries=5)
def deliver_gateway_event(event):
    deliveries = delivery_count()
    for _ in range(deliveries):
        post_signed_event(event)
    return deliveries

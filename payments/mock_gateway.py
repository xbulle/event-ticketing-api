import json
import random
import urllib.request
import uuid

from django.conf import settings

from .services import sign_payload


def build_gateway_event(payment, outcome):
    return {
        "event_id": f"evt_{uuid.uuid4().hex}",
        "reference": str(payment.reference),
        "txn_id": f"TXN{uuid.uuid4().hex[:12].upper()}",
        "status": "SUCCESS" if outcome == "success" else "FAILED",
        "amount": str(payment.amount),
    }


def delivery_count():
    return 2 if random.random() < settings.MOCK_GATEWAY_DUPLICATE_RATE else 1


def post_signed_event(event):
    body = json.dumps(event).encode()
    request = urllib.request.Request(
        settings.PAYMENT_WEBHOOK_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Gateway-Signature": sign_payload(body),
        },
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status

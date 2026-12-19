"""WebSocket routing for Tonal backend."""

from django.urls import re_path
from config.consumers import CallConsumer, TestConsumer

websocket_urlpatterns = [
    re_path(r"ws/test/$", TestConsumer.as_asgi()),
    re_path(
        r"ws/call/(?P<call_id>[0-9a-fA-F-]{36})/$",
        CallConsumer.as_asgi(),
    ),
]

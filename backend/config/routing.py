"""WebSocket routing for Tonal backend."""

from django.urls import re_path
from config.consumers import TestConsumer

websocket_urlpatterns = [
    re_path(r'ws/test/$', TestConsumer.as_asgi()),
]

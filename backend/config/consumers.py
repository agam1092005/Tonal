"""WebSocket consumers for Tonal backend."""

from channels.generic.websocket import AsyncWebsocketConsumer
import json


class TestConsumer(AsyncWebsocketConsumer):
    """Test WebSocket consumer for verifying Channels setup."""
    
    async def connect(self):
        await self.accept()
        await self.send(text_data=json.dumps({
            'message': 'WebSocket connected',
            'status': 'ok'
        }))
    
    async def disconnect(self, close_code):
        pass
    
    async def receive(self, text_data):
        data = json.loads(text_data)
        await self.send(text_data=json.dumps({
            'echo': data,
            'status': 'ok'
        }))

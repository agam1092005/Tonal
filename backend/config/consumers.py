"""WebSocket consumers for Tonal backend."""

from channels.generic.websocket import AsyncWebsocketConsumer
import json


class TestConsumer(AsyncWebsocketConsumer):
    """Test WebSocket consumer for verifying Channels setup.
    
    Note: This is a test-only endpoint. Production consumers must implement
    proper authentication checks before accepting connections.
    """
    
    async def connect(self):
        # Check authentication (required for production consumers)
        user = self.scope.get('user')
        if not user or not user.is_authenticated:
            await self.close()
            return
        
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

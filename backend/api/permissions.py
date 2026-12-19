"""Custom permissions for API views."""

from rest_framework.permissions import IsAuthenticated

# Re-export for convenience; extend here as project grows
__all__ = ['IsAuthenticated']

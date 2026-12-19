"""Django signals for auto-creating related user models."""

from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import User, VoiceProfile, GuardrailSettings


@receiver(post_save, sender=User)
def create_user_profile_and_settings(sender, instance, created, **kwargs):
    """Auto-create VoiceProfile and GuardrailSettings when User is created.
    
    This ensures all users have these related records regardless of how they
    were created (admin, createsuperuser, API, shell, bulk import, etc.).
    """
    if created:
        VoiceProfile.objects.get_or_create(user=instance)
        GuardrailSettings.objects.get_or_create(user=instance)

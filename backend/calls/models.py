"""Models for call session management."""

from django.db import models
from core.models import User
import uuid


class Call(models.Model):
    """Represents a translation call session."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    start_time = models.DateTimeField(auto_now_add=True)
    end_time = models.DateTimeField(null=True, blank=True)
    source_language = models.CharField(max_length=10, default='en')
    target_language = models.CharField(max_length=10, default='hi')
    status = models.CharField(max_length=20, default='active')
    
    class Meta:
        indexes = [
            models.Index(fields=['user', '-start_time']),
        ]
    
    def __str__(self):
        return f"Call {self.id} - {self.user.email}"


class Transcription(models.Model):
    """Stores transcription and translation results."""
    call = models.ForeignKey(Call, on_delete=models.CASCADE, related_name='transcriptions')
    timestamp = models.DateTimeField(auto_now_add=True)
    original_text = models.TextField()
    translated_text = models.TextField()
    source_language = models.CharField(max_length=10)
    target_language = models.CharField(max_length=10)
    confidence = models.FloatField(null=True, blank=True, default=None)
    is_final = models.BooleanField(default=False)
    
    class Meta:
        indexes = [
            models.Index(fields=['call', 'timestamp']),
        ]
    
    def __str__(self):
        return f"Transcription {self.id} for Call {self.call.id}"


class GuardrailAction(models.Model):
    """Audit trail for guardrail decisions."""
    ACTION_CHOICES = [
        ('hold', 'Hold'),
        ('sanitize', 'Sanitize'),
        ('rephrase', 'Rephrase'),
    ]
    
    call = models.ForeignKey(Call, on_delete=models.CASCADE, related_name='guardrail_actions')
    original_text = models.TextField()
    action_type = models.CharField(max_length=10, choices=ACTION_CHOICES)
    reason = models.CharField(max_length=100)
    result_text = models.TextField()
    user_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        indexes = [
            models.Index(fields=['call', '-created_at']),
        ]
    
    def __str__(self):
        return f"GuardrailAction {self.action_type} for Call {self.call.id}"


class MeetingNote(models.Model):
    """Post-call meeting notes with approval workflow."""
    APPROVAL_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]
    
    call = models.OneToOneField(Call, on_delete=models.CASCADE)
    transcript_json = models.JSONField()
    decisions = models.JSONField(null=True, blank=True)
    follow_ups = models.JSONField(null=True, blank=True)
    approval_status = models.CharField(max_length=20, choices=APPROVAL_CHOICES, default='pending')
    notion_page_id = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        indexes = [
            models.Index(fields=['approval_status']),
        ]
    
    def __str__(self):
        return f"MeetingNote for Call {self.call.id}"

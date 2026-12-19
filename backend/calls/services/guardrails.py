"""Policy-driven guardrail engine: sensitive data holds, register control, and profanity sanitization."""

import logging
import re
from typing import Callable, List, Optional, Tuple

from better_profanity import profanity

from calls.models import GuardrailAction
from core.models import GuardrailSettings

logger = logging.getLogger(__name__)

SENSITIVE_PATTERNS = {
    "email": r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "credit_card": r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
    "phone": r"(?:\+?\d{1,3}[\s-]?)?\b\d{10}\b",
    "price": r"(?:\$|₹|USD\s?|INR\s?)\d+(?:,\d{3})*(?:\.\d{1,2})?",
    "number_sequence": r"\b\d{10,}\b",
}

HINDI_PROFANITY_LIST = (
    "गुंडा",
    "बकवास",
    "बेवकूफ",
    "कमीना",
    "हरामखोर",
    "चूतिया",
    "madarchod",
    "behenchod",
    "chutiya",
    "bakwas",
    "bewakoof",
    "kamina",
)


class SensitiveDataDetector:
    """Detects and masks sensitive data such as PII and prices."""

    def __init__(self, patterns: Optional[dict] = None):
        self.patterns = patterns or SENSITIVE_PATTERNS

    def detect(self, text: str) -> List[Tuple[str, str]]:
        """Return list of (pattern_name, matched_text) tuples found in text."""
        matches = []
        seen_spans = set()
        for pattern_name, pattern_regex in self.patterns.items():
            for match in re.finditer(pattern_regex, text):
                span = (match.start(), match.end())
                if span not in seen_spans:
                    seen_spans.add(span)
                    matches.append((pattern_name, match.group()))
        return matches

    def mask(self, text: str) -> str:
        """Replace detected sensitive data with redacted placeholders."""
        masked_text = text
        for pattern_name, pattern_regex in self.patterns.items():
            masked_text = re.sub(pattern_regex, f"[{pattern_name.upper()}]", masked_text)
        return masked_text


class RegisterAdjuster:
    """Adjusts phrasing between formal and informal registers for EN/HI."""

    FORMAL_REPLACEMENTS = {
        "yo": "Hello",
        "hey": "Hello",
        "thanks": "thank you",
        "gonna": "going to",
        "wanna": "want to",
        "yaar": "जी",
        "tu": "आप",
        "तुम": "आप",
        "शुक्रिया": "धन्यवाद",
    }

    INFORMAL_REPLACEMENTS = {
        "Hello": "Hey",
        "thank you": "thanks",
        "धन्यवाद": "शुक्रिया",
    }

    def adjust_tone(self, text: str, target_register: str = "formal") -> Tuple[str, bool]:
        """Adjust text toward formal or informal register; returns (updated_text, changed)."""
        replacements = self.FORMAL_REPLACEMENTS if target_register == "formal" else self.INFORMAL_REPLACEMENTS
        updated = text
        for source, target in replacements.items():
            if source.isascii():
                updated = re.sub(rf"\b{re.escape(source)}\b", target, updated, flags=re.IGNORECASE)
            else:
                updated = updated.replace(source, target)
        return updated, updated != text


class ProfanityDetector:
    """Detects and sanitizes English, Hindi, and Hinglish profanity."""

    def __init__(
        self,
        hindi_profanity_list: Optional[Tuple[str, ...]] = None,
        llm_rewriter: Optional[Callable[[str], str]] = None,
    ):
        profanity.load_censor_words()
        self.hindi_profanity_list = tuple(hindi_profanity_list or HINDI_PROFANITY_LIST)
        self.llm_rewriter = llm_rewriter

    def detect(self, text: str) -> Tuple[bool, Optional[str]]:
        """Return (is_profane, reason) if text contains English or Hindi/Hinglish profanity."""
        if profanity.contains_profanity(text):
            return True, "profanity"

        lowered = text.lower()
        for term in self.hindi_profanity_list:
            if term.lower() in lowered:
                return True, "profanity"

        return False, None

    def sanitize(self, text: str) -> str:
        """Sanitize profanity using optional LLM rewriter, falling back to lexicon censoring."""
        is_profane, _ = self.detect(text)
        if not is_profane:
            return text

        if self.llm_rewriter is not None:
            try:
                rewritten = self.llm_rewriter(text)
                if rewritten and rewritten.strip():
                    return rewritten
            except Exception as exc:
                logger.warning("LLM profanity rewrite failed, falling back to lexicon censor: %s", exc)

        censored = profanity.censor(text)
        for term in self.hindi_profanity_list:
            pattern = re.compile(re.escape(term), flags=re.IGNORECASE)
            censored = pattern.sub("****", censored)
        return censored


class GuardrailProcessor:
    """Applies user-configured guardrails in sequence and records audit actions."""

    def __init__(
        self,
        user,
        call=None,
        settings_obj: Optional[GuardrailSettings] = None,
        sensitive_detector: Optional[SensitiveDataDetector] = None,
        register_adjuster: Optional[RegisterAdjuster] = None,
        profanity_detector: Optional[ProfanityDetector] = None,
    ):
        self.user = user
        self.call = call
        self.settings = settings_obj or GuardrailSettings.objects.get_or_create(user=user)[0]
        self.sensitive_detector = sensitive_detector or SensitiveDataDetector()
        self.register_adjuster = register_adjuster or RegisterAdjuster()
        self.profanity_detector = profanity_detector or ProfanityDetector()

    def _record_action(self, original_text: str, action_type: str, reason: str, result_text: str):
        if self.call is None:
            return None
        return GuardrailAction.objects.create(
            call=self.call,
            original_text=original_text,
            action_type=action_type,
            reason=reason,
            result_text=result_text,
        )

    def process(self, text: str, target_register: str = "formal") -> dict:
        """Apply enabled guardrails and return processed text, actions, and hold status."""
        actions = []
        processed_text = text
        holds_active = False

        # 1. Sensitive data hold
        if self.settings.sensitive_data_enabled:
            sensitive_matches = self.sensitive_detector.detect(text)
            if sensitive_matches:
                holds_active = True
                record = self._record_action(text, "hold", "sensitive_data", processed_text)
                actions.append(
                    {
                        "id": record.id if record else None,
                        "rule": "sensitive_data",
                        "action": "hold",
                        "matches": sensitive_matches,
                        "hold_until_approval": True,
                    }
                )

        # 2. Register / tone adjustment
        if self.settings.register_enabled:
            adjusted, changed = self.register_adjuster.adjust_tone(processed_text, target_register)
            if changed:
                processed_text = adjusted
                record = self._record_action(text, "rephrase", "register", processed_text)
                actions.append(
                    {
                        "id": record.id if record else None,
                        "rule": "register",
                        "action": "rephrase",
                    }
                )

        # 3. Profanity detection & sanitization
        if self.settings.profanity_enabled:
            is_profane, _ = self.profanity_detector.detect(processed_text)
            if is_profane:
                processed_text = self.profanity_detector.sanitize(processed_text)
                record = self._record_action(text, "sanitize", "profanity", processed_text)
                actions.append(
                    {
                        "id": record.id if record else None,
                        "rule": "profanity",
                        "action": "sanitize",
                    }
                )

        return {
            "original": text,
            "processed": processed_text,
            "actions": actions,
            "holds_active": holds_active,
        }

"""Speech intelligence helpers: code-switching, fillers, glossary protection, clauses, and prosody."""

import re
from typing import Iterable, List, Optional, Tuple

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_RE = re.compile(r"[A-Za-z]")

# Leading/isolated English & Hindi fillers removed before translation so output sounds crisp.
_EN_FILLER_RE = re.compile(r"(?i)(?:^|(?<=[\s,.;:!?]))(?:u+m+|u+h+|e+r+|h+m+|a+h+|you know|i mean)(?=$|[\s,.;:!?])")
_HI_FILLER_RE = re.compile(r"(?:^|(?<=[\s,.;:!?।]))(?:अरे+|उम्म+|हम्म+)(?=$|[\s,.;:!?।])")
_MULTISPACE_RE = re.compile(r"\s{2,}")
_CLAUSE_PUNCT = (",", ".", "?", "!", ";", "।", ":")
_INLINE_ACRONYM_RE = re.compile(r"\b(?:[A-Z]{2,6}(?:\s+[A-Z]{2,6})?|\d{1,2}(?::\d{2})?\s?(?:AM|PM|IST|UTC|EST|PST))\b")

_MIN_WORDS_FOR_FORCED_CLAUSE = 7


def strip_fillers(text: str) -> str:
    """Remove isolated conversational fillers while keeping meaningful phrasing intact."""
    if not text:
        return ""
    cleaned = _EN_FILLER_RE.sub("", text)
    cleaned = _HI_FILLER_RE.sub("", cleaned)
    # Clean orphaned/duplicate punctuation left behind after removing consecutive fillers.
    cleaned = re.sub(r"[,;:]+\s*(?=[,;:])", "", cleaned)
    cleaned = re.sub(r"^[\s,;:]+", "", cleaned)
    cleaned = re.sub(r"\s+([,.!?;:।])", r"\1", cleaned)
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip()
    return cleaned or text.strip()


def detect_script_profile(text: str) -> dict:
    """Return Devanagari vs Latin character counts and dominant script."""
    deva = len(_DEVANAGARI_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    total = deva + latin
    if total == 0:
        return {"deva": 0, "latin": 0, "dominant": "unknown", "ratio": 0.0}
    if deva >= latin:
        return {"deva": deva, "latin": latin, "dominant": "hi", "ratio": deva / total}
    return {"deva": deva, "latin": latin, "dominant": "en", "ratio": latin / total}


def should_passthrough_language(text: str, source_lang: str, target_lang: str) -> bool:
    """Skip translation when a code-switched utterance is already overwhelmingly in target_lang."""
    src = (source_lang or "").split("-")[0].lower()
    tgt = (target_lang or "").split("-")[0].lower()
    if src == tgt or tgt not in ("en", "hi"):
        return False
    profile = detect_script_profile(text)
    return profile["dominant"] == tgt and profile["ratio"] >= 0.85 and (profile["deva"] + profile["latin"]) >= 4


def _build_term_pattern(term: str, case_sensitive: bool) -> re.Pattern:
    escaped = re.escape(term)
    flags = 0 if case_sensitive else re.IGNORECASE
    if term and term[0].isascii() and term[0].isalnum():
        escaped = r"\b" + escaped
    if term and term[-1].isascii() and term[-1].isalnum():
        escaped = escaped + r"\b"
    return re.compile(escaped, flags)


def protect_terms(
    text: str,
    glossary_terms: Optional[Iterable] = None,
    protect_acronyms: bool = True,
) -> Tuple[str, List[Tuple[str, str, str]]]:
    """Replace custom glossary terms & inline acronyms/times with placeholders before translation.

    Returns (protected_text, mappings) where each mapping is (placeholder, target_term, tts_text).
    """
    if not text:
        return text, []

    mappings: List[Tuple[str, str, str]] = []
    protected = text
    idx = 0

    sorted_terms = sorted(
        [t for t in (glossary_terms or []) if getattr(t, "is_active", True) and getattr(t, "source_term", "")],
        key=lambda t: len(t.source_term),
        reverse=True,
    )
    for term in sorted_terms:
        pattern = _build_term_pattern(term.source_term, bool(getattr(term, "case_sensitive", False)))
        if not pattern.search(protected):
            continue
        placeholder = f"__TGL{idx}__"
        idx += 1
        target = term.target_term
        tts_value = (getattr(term, "pronunciation_hint", "") or "").strip() or target
        protected = pattern.sub(placeholder, protected)
        mappings.append((placeholder, target, tts_value))

    if protect_acronyms:
        for match in list(_INLINE_ACRONYM_RE.finditer(protected)):
            token = match.group(0)
            if token.startswith("__TGL"):
                continue
            placeholder = f"__TGL{idx}__"
            idx += 1
            protected = protected.replace(token, placeholder, 1)
            mappings.append((placeholder, token, token))

    return protected, mappings


def restore_terms(text: str, mappings: List[Tuple[str, str, str]], for_tts: bool = False) -> str:
    """Restore placeholders with preferred target terms (or pronunciation hints for TTS)."""
    if not text or not mappings:
        return text
    restored = text
    for placeholder, target, tts_value in mappings:
        replacement = tts_value if for_tts else target
        restored = re.sub(re.escape(placeholder), lambda _m, r=replacement: r, restored, flags=re.IGNORECASE)
    return restored


def extract_ready_clause(stable_text: str, already_emitted: str) -> Optional[str]:
    """Return the next unspoken stabilized clause when ready for speculative translation & TTS.

    Triggers on natural clause punctuation (`, . ? ! ; । :`) or when >= 7 new words are stable.
    """
    stable = (stable_text or "").strip()
    emitted = (already_emitted or "").strip()
    if not stable:
        return None

    if emitted:
        if stable.startswith(emitted):
            remainder = stable[len(emitted) :].lstrip(" ,;:")
        elif stable.lower().startswith(emitted.lower()):
            remainder = stable[len(emitted) :].lstrip(" ,;:")
        else:
            return None
    else:
        remainder = stable

    remainder = remainder.strip()
    if not remainder:
        return None

    # Prefer cutting cleanly at the last clause punctuation boundary.
    last_punct_idx = -1
    for ch in _CLAUSE_PUNCT:
        pos = remainder.rfind(ch)
        if pos > last_punct_idx:
            last_punct_idx = pos

    if last_punct_idx >= 0:
        candidate = remainder[: last_punct_idx + 1].strip()
        if len(candidate.split()) >= 2 or len(candidate) >= 8:
            return candidate

    words = remainder.split()
    if len(words) >= _MIN_WORDS_FOR_FORCED_CLAUSE:
        return " ".join(words[:_MIN_WORDS_FOR_FORCED_CLAUSE]).strip()

    return None


def compute_unspoken_tail(full_text: str, already_emitted: str) -> str:
    """Return only the portion of a finalized sentence not already spoken by clause streaming."""
    full = (full_text or "").strip()
    emitted = (already_emitted or "").strip()
    if not emitted:
        return full
    if full.startswith(emitted) or full.lower().startswith(emitted.lower()):
        return full[len(emitted) :].lstrip(" ,;:.।").strip()
    return full


def estimate_speaking_speed(text: str, duration_s: Optional[float]) -> float:
    """Map observed speaker pace (words/sec) to a safe ElevenLabs speed multiplier [0.90, 1.18]."""
    if not text or not duration_s or duration_s <= 0.35:
        return 1.0
    words = len(text.split())
    if words < 3:
        return 1.0
    wps = words / duration_s
    # Typical conversational baseline is ~2.4–2.8 words/sec.
    if wps <= 1.8:
        return 0.92
    if wps >= 4.0:
        return 1.16
    return round(max(0.90, min(1.18, 0.90 + (wps - 1.8) * 0.12)), 2)


def detect_prosody_style(text: str) -> float:
    """Return a light ElevenLabs style boost for expressive questions and exclamations."""
    stripped = (text or "").strip()
    if not stripped:
        return 0.0
    if "!" in stripped:
        return 0.30
    if "?" in stripped:
        return 0.18
    return 0.05

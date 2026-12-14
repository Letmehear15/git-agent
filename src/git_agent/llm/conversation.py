"""Application-level handling of unavailable conversation memory."""
import re

NO_HISTORY_ANSWER = (
    "I don't know. No earlier conversation is available in this chat. "
    "Starting a new chat or using /clear removes the previous conversation history."
)

# Detect requests about the dialogue, not Git history (commits, reflog, etc.).
RECALL_PATTERNS = (
    r"\b(?:what|which)\b.{0,80}\b(?:did|were|have|had)\s+(?:we|i|you)\b.{0,80}\b(?:discuss|talk|ask|say|said|mention|tell|told|suggest|recommend)",
    r"\b(?:what|which)\b.{0,80}\b(?:we|i|you)\s+(?:discussed|mentioned|asked|said|suggested|recommended)\b",
    r"\b(?:remember|recall|remind)\b.{0,100}\b(?:discuss|talk|conversation|chat|message|question|said|asked|told|earlier|before|previous|last)\b",
    r"\b(?:previous|earlier|last|first|prior)\s+(?:conversation|chat|session|message|question|answer|command|topic)\b",
    r"\b(?:our|this)\s+(?:conversation|discussion|chat)\b",
    r"\b(?:what|which)\b.{0,80}\b(?:was|were)\s+(?:discussed|said|asked|mentioned)\b",
    r"(?:что|какую|какой|о ч[её]м).{0,80}(?:мы|я|ты|вы).{0,80}(?:обсуждал|говорил|спрашивал|сказал|упоминал|советовал)",
    r"(?:помнишь|напомни|вспомни).{0,100}(?:обсуждал|говорил|чат|переписк|вопрос|раньше|ранее|до этого)",
    r"(?:предыдущ|прошл|последн).{0,20}(?:сообщени|вопрос|разговор|чат|тем[ау]|команд)",
)


def asks_about_conversation(question: str) -> bool:
    return any(re.search(pattern, question, re.I | re.S) for pattern in RECALL_PATTERNS)


def field(message, key, default=None):
    return message.get(key, default) if isinstance(message, dict) else getattr(message, key, default)


def has_conversation(history) -> bool:
    # Instructions, tools and orphaned assistant messages are not evidence of
    # an actual earlier conversation. Accept both dicts and Ollama Messages.
    return any(field(m, 'role') == 'user' and str(field(m, 'content', '') or '').strip()
               for m in (history or []))


def unavailable_recall(question: str, history) -> bool:
    if not asks_about_conversation(question):
        return False
    unavailable_session = re.search(
        r'\bbefore\s+(?:(?:the|you|we|i)\s+)*(?:/clear|clear(?:ed|ing)?|reset\s+(?:the\s+)?chat)'
        r'|\b(?:previous|last|prior|another)\s+(?:chat|session|conversation)\b'
        r'|до\s+(?:очистки|/clear)|(?:прошл|предыдущ).{0,10}(?:чат|сесси)',
        question, re.I,
    )
    return not has_conversation(history) or bool(unavailable_session)


def claims_prior_conversation(answer: str) -> bool:
    """Catch explicit invented recollections even if the question was indirect."""
    return bool(re.search(
        r'\bwe\s+(?:(?:previously|earlier|already|just)\s+)?(?:discussed|talked)\b'
        r'|\byou\s+(?:previously|earlier)\s+(?:mentioned|asked|told|said)\b'
        r'|\b(?:earlier|previously),?\s+you\s+(?:mentioned|asked|told|said)\b'
        r'|\b(?:earlier|previous)\s+(?:in\s+(?:this|our)\s+)?(?:conversation|discussion|chat)\b'
        r'|мы\s+(?:(?:ранее|раньше|уже)\s+)?(?:обсуждали|говорили)'
        r'|(?:вы|ты)\s+(?:ранее|раньше)\s+(?:спрашивали|упоминали|спрашивал|упоминал)',
        answer, re.I,
    ))

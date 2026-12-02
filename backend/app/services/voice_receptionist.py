"""Turn handling for the AI receptionist: what the caller wants, the answer to give, and the TwiML.

Everything here is deterministic and has no I/O, so it can be tested exhaustively. Model-generated
answers are layered on top by receptionist_flow, and only when the workspace has connected OpenAI.
"""

import re
from dataclasses import dataclass
from typing import Literal, Optional, Sequence

from twilio.twiml.voice_response import Gather, VoiceResponse

Intent = Literal["silence", "goodbye", "handoff", "appointment", "lead", "question"]

GOODBYE = re.compile(r"\b(goodbye|bye|that'?s all|that is all|nothing else|no thanks)\b", re.IGNORECASE)
HANDOFF_PHRASES = re.compile(
    r"\b(human|real person|representative|operator|manager|transfer me|speak to (?:a |someone|somebody)"
    r"|talk to (?:a |someone|somebody)|a person)\b",
    re.IGNORECASE,
)
APPOINTMENT = re.compile(
    r"\b(appointment|book|booking|schedule|reschedule|consultation|visit)\b", re.IGNORECASE
)
LEAD_INTEREST = re.compile(
    r"\b(call me back|call me|contact me|interested|quote|pricing|price|how much)\b", re.IGNORECASE
)
# The name must be capitalised, so "this is a problem" does not become a caller name.
NAME_PATTERN = re.compile(r"(?i:my name is|this is|i am|i'm)\s+([A-Z][a-zA-Z'\-]{1,49})")

NO_ANSWER_TEXT = (
    "I don't have that information. I can take your details so a team member can follow up, "
    "or connect you with someone now."
)
SILENCE_TEXT = "Sorry, I didn't catch that. Could you say that again?"
GOODBYE_TEXT = "Thank you for calling. Goodbye."
APPOINTMENT_TEXT = (
    "I have noted your appointment request. A team member will confirm the time with you."
)
LEAD_TEXT = "Thank you. I have passed your details to the team."
HANDOFF_UNAVAILABLE_TEXT = (
    "No one is available to take your call right now. We have noted that you want a call back."
)
TURN_LIMIT_TEXT = "Thank you for your time. A team member will follow up with you."
MAX_ANSWER_CHARACTERS = 400

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "are", "you", "your", "what", "when", "where", "does", "with", "have",
        "this", "that", "from", "can", "how", "our", "any", "about", "there", "they", "will", "would",
        "could", "should", "please", "tell", "know", "want", "need",
    }
)


@dataclass(frozen=True)
class TurnDecision:
    intent: Intent
    caller_name: Optional[str] = None


def classify_turn(
    speech: str,
    *,
    escalation_keywords: Sequence[str],
    can_transfer: bool,
    can_book: bool,
    can_qualify: bool,
) -> TurnDecision:
    """Work out what the caller wants from one spoken turn. Order matters: goodbye wins, then handoff."""
    text = " ".join(speech.split())
    if not text:
        return TurnDecision("silence")
    if GOODBYE.search(text):
        return TurnDecision("goodbye")
    lowered = text.lower()
    keyword_hit = any(word.strip() and word.strip().lower() in lowered for word in escalation_keywords)
    if can_transfer and (keyword_hit or HANDOFF_PHRASES.search(text)):
        return TurnDecision("handoff")
    if can_book and APPOINTMENT.search(text):
        return TurnDecision("appointment")
    name_match = NAME_PATTERN.search(text)
    if can_qualify and (name_match or LEAD_INTEREST.search(text)):
        return TurnDecision("lead", caller_name=name_match.group(1) if name_match else None)
    return TurnDecision("question")


def _terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {word for word in words if len(word) >= 3 and word not in _STOPWORDS}


@dataclass(frozen=True)
class FaqAnswer:
    text: str
    source_title: str


def answer_from_documents(
    question: str, documents: Sequence[tuple[str, str]]
) -> Optional[FaqAnswer]:
    """Answer from the workspace's own documents, quoting the sentences that match the question best.

    Returns None when no document shares a term with the question. The caller then says so
    rather than guessing.
    """
    question_terms = _terms(question)
    if not question_terms:
        return None
    best: tuple[int, str, str] | None = None
    for title, content in documents:
        score = 2 * len(question_terms & _terms(title)) + len(question_terms & _terms(content))
        if score > 0 and (best is None or score > best[0]):
            best = (score, title, content)
    if best is None:
        return None
    _, title, content = best
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", " ".join(content.split())) if s.strip()]
    if not sentences:
        # A matching title with no content says nothing to the caller, so it is not an answer.
        return None
    ranked = sorted(
        ((len(question_terms & _terms(sentence)), index, sentence) for index, sentence in enumerate(sentences)),
        key=lambda item: (-item[0], item[1]),
    )
    chosen = [sentence for hits, _, sentence in ranked[:2] if hits > 0]
    if not chosen:
        chosen = sentences[:1]
    text = " ".join(chosen)[:MAX_ANSWER_CHARACTERS].strip()
    return FaqAnswer(text=text, source_title=title)


def gather_speech(action_url: str, prompt: str) -> str:
    """Say the prompt and listen for the caller. With no answer, Twilio comes back as a silent turn."""
    response = VoiceResponse()
    gather = Gather(
        input="speech",
        action=action_url,
        method="POST",
        speech_timeout="auto",
        timeout=5,
    )
    gather.say(prompt)
    response.append(gather)
    response.redirect(action_url, method="POST")
    return str(response)


def say_and_hangup(text: str) -> str:
    response = VoiceResponse()
    response.say(text)
    response.hangup()
    return str(response)


def say_and_dial(text: str, phone_number: str) -> str:
    response = VoiceResponse()
    response.say(text)
    response.dial(phone_number)
    return str(response)


def not_in_service() -> str:
    """The same answer for every unknown number, so callers cannot tell which numbers exist."""
    return say_and_hangup("This number is not in service.")

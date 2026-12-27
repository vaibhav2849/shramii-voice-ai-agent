"""LangChain model factory, prompts, and bilingual structured extractor.

Supports three modes controlled by LLM_PROVIDER in .env:
- "mock"   : Zero-cost offline LangChain RunnableLambda simulating structured LLM output
- "openai" : Real ChatOpenAI(...).with_structured_output(ExtractedRepairDetails)
- "gemini" : Real ChatGoogleGenerativeAI(...).with_structured_output(ExtractedRepairDetails)
"""

from __future__ import annotations

import re
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda

from src.config import Settings
from src.schemas import ExtractedRepairDetails

DETAIL_EXTRACTION_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            (
                "You are the Detail Collection Agent for a home appliance repair service in India. "
                "The customer may reply in English, Hindi (Devanagari), or Hinglish. "
                "Extract structured JSON matching the schema.\n"
                "Rules:\n"
                "1. Allowed time slots: '09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00'.\n"
                "2. If time is vague or uncertain (e.g., 'sometime after lunch, maybe'), set preferred_time_slot=null, is_time_ambiguous=true, needs_human=true.\n"
                "3. Burning smell, smoke, sparks, or electric shock => intent='EMERGENCY', urgency='EMERGENCY', safety_hazard=true, needs_human=true.\n"
                "4. 'Do not call me again' / 'call mat karo' => intent='DND_OPT_OUT'.\n"
                "5. Contradicting a confirmation ('actually I will not be home') => intent='CANCEL_CONTRADICTION'.\n"
                "6. Never guess repair prices or unmentioned details."
            ),
        ),
        (
            "human",
            (
                "Booked appliance: {appliance}\n"
                "Booked slot: {booked_slot}\n"
                "Calling step outcome: {call_status}\n"
                "Customer follow-up message: {follow_up_text}"
            ),
        ),
    ]
)

# --- Rule-backed offline simulator (used ONLY when LLM_PROVIDER=mock) ---

_DND_PATTERNS = [
    r"do\s+not\s+call",
    r"don'?t\s+call",
    r"stop\s+calling",
    r"never\s+call",
    r"remove\s+(my\s+)?number",
    r"call\s+mat\s+kar",
    r"dobara\s+call\s+mat",
    r"कॉल\s+मत\s+कर",
]

_EMERGENCY_PATTERNS = [
    r"burning\s+smell",
    r"\bsmoke\b",
    r"\bspark(s|ing)?\b",
    r"\bfire\b",
    r"electric\s+shock",
    r"short\s+circuit",
    r"jalne\s+ki\s+badboo",
    r"dhua+n?",
    r"current\s+lag",
    r"जलने\s+की\s+बदबू",
    r"धुआ",
    r"चिंगारी",
    r"शॉक",
]

_CONTRADICTION_CANCEL_PATTERNS = [
    r"not\s+(be\s+)?(at\s+)?home",
    r"won'?t\s+be\s+(at\s+)?home",
    r"will\s+not\s+be\s+available",
    r"out\s+of\s+town",
    r"please\s+cancel",
    r"cancel\s+(the\s+)?visit",
    r"ghar\s+par?\s+nahi",
    r"घर\s+पर\s+नहीं",
]

_AMBIGUOUS_TIME_PATTERNS = [
    r"sometime",
    r"after\s+lunch",
    r"maybe",
    r"anytime",
    r"later\s+today",
    r"dopahar\s+ke\s+baad",
    r"shayad",
    r"कभी\s+भी",
    r"दोपहर\s+के\s+बाद",
    r"शायद",
]

_QUESTION_PATTERNS = [
    r"\?",
    r"how\s+much",
    r"what\s+is\s+the\s+(cost|price|fee|charge|warranty)",
    r"repair\s+cost",
    r"kitn[aei]\s+(lagega|paise|rupay|kharcha|charge|cost)",
    r"कितन[ाेी]\s+(लगेगा|पैस|खर्च)",
    r"warranty",
    r"payment\s+method",
    r"pay\s+by\s+upi",
    r"reschedul(e|ing)\s+fee",
    r"cancel(lation)?\s+fee",
    r"inspection\s+fee",
]

_APPLIANCE_MAP = {
    "ac": "AC",
    "air conditioner": "AC",
    "एसी": "AC",
    "washing machine": "Washing Machine",
    "वॉशिंग मशीन": "Washing Machine",
    "fridge": "Refrigerator",
    "refrigerator": "Refrigerator",
    "फ्रिज": "Refrigerator",
    "microwave": "Microwave",
    "माइक्रोवेव": "Microwave",
    "geyser": "Geyser",
    "गीज़र": "Geyser",
    "गीजर": "Geyser",
    "ro": "RO Water Purifier",
    "water purifier": "RO Water Purifier",
}


def _detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    hinglish_markers = ["nahi", "kar", "do", "mera", "meri", "hai", "se", "ke", "paas", "mat", "badboo", "baje", "ghar", "kitna"]
    lower_tokens = set(re.findall(r"[a-z]+", text.lower()))
    if len(lower_tokens.intersection(hinglish_markers)) >= 2:
        return "hinglish"
    return "en"


def _matches_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text, flags=re.IGNORECASE) for p in patterns)


def _extract_time_slot(text: str) -> tuple[str | None, str | None, bool]:
    lower = text.lower()
    slot_patterns = [
        ("09:00-11:00", r"(0?9\s*(:00)?\s*(to|-|से)\s*11(\s*:00)?\s*(am|बजे)?|09:00-11:00)"),
        ("11:00-13:00", r"(11\s*(:00)?\s*(to|-|से)\s*(1|13)(\s*:00)?\s*(pm|बजे)?|11:00-13:00)"),
        ("14:00-16:00", r"((2|14)\s*(:00)?\s*(to|-|से)\s*(4|16)(\s*:00)?\s*(pm|बजे)?|14:00-16:00)"),
        ("16:00-18:00", r"((4|16)\s*(:00)?\s*(to|-|से)\s*(6|18)(\s*:00)?\s*(pm|बजे)?|16:00-18:00)"),
    ]
    for canonical, pat in slot_patterns:
        m = re.search(pat, lower)
        if m:
            return canonical, m.group(0).strip(), False

    for pat in _AMBIGUOUS_TIME_PATTERNS:
        m = re.search(pat, lower)
        if m:
            # Capture full clause for clear human handoff context.
            return None, text.strip(), True
    return None, None, False


def _extract_landmark(text: str) -> str | None:
    patterns = [
        r"((?:near|opposite|behind|next to|landmark[:\s]+)\s*[A-Za-z0-9\s]+?)(?:[.,;]|$)",
        r"([\u0900-\u097FA-Za-z0-9\s]+?\s+(?:के पास|के पीछे|के सामने))",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            cleaned = m.group(1).strip()
            cleaned = re.sub(r"\s+(keep|please|between|works|tomorrow|on|from).*$", "", cleaned, flags=re.IGNORECASE).strip()
            if 3 <= len(cleaned) <= 80:
                return cleaned
    return None


def _extract_appliance(text: str, default_appliance: str | None) -> str | None:
    lower = text.lower()
    for key, label in _APPLIANCE_MAP.items():
        if key in lower:
            return label
    return default_appliance


def _mock_structured_extract(prompt_value: Any) -> ExtractedRepairDetails:
    """Parse formatted ChatPromptValue offline while honoring the real LangChain chain."""
    # Extract the original user message & context from the last HumanMessage.
    human_text = prompt_value.to_messages()[-1].content
    appliance_m = re.search(r"Booked appliance:\s*(.*)", human_text)
    status_m = re.search(r"Calling step outcome:\s*(.*)", human_text)
    msg_m = re.search(r"Customer follow-up message:\s*(.*)", human_text, flags=re.DOTALL)

    default_appliance = appliance_m.group(1).strip() if appliance_m else None
    call_status = status_m.group(1).strip() if status_m else "CONFIRM"
    text = msg_m.group(1).strip() if msg_m else ""

    language = _detect_language(text)
    appliance = _extract_appliance(text, default_appliance)
    landmark = _extract_landmark(text)
    slot, raw_time, is_ambiguous = _extract_time_slot(text)

    # 1. DND opt-out check (highest compliance priority)
    if _matches_any(text, _DND_PATTERNS):
        return ExtractedRepairDetails(
            language=language,
            intent="DND_OPT_OUT",
            appliance=appliance,
            problem_description=None,
            address_landmark=None,
            preferred_time_slot=None,
            raw_time_preference=None,
            is_time_ambiguous=False,
            urgency="LOW",
            safety_hazard=False,
            customer_question=None,
            needs_human=False,
            confidence=0.99,
        )

    # 2. Emergency / safety hazard check (highest safety priority)
    if _matches_any(text, _EMERGENCY_PATTERNS):
        return ExtractedRepairDetails(
            language=language,
            intent="EMERGENCY",
            appliance=appliance,
            problem_description=text.strip(),
            address_landmark=landmark,
            preferred_time_slot=None,
            raw_time_preference=None,
            is_time_ambiguous=False,
            urgency="EMERGENCY",
            safety_hazard=True,
            customer_question=None,
            needs_human=True,
            confidence=0.98,
        )

    # 3. Contradiction after pressing 1 (or explicit cancellation phrasing)
    if _matches_any(text, _CONTRADICTION_CANCEL_PATTERNS):
        return ExtractedRepairDetails(
            language=language,
            intent="CANCEL_CONTRADICTION",
            appliance=appliance,
            problem_description=None,
            address_landmark=landmark,
            preferred_time_slot=None,
            raw_time_preference=None,
            is_time_ambiguous=False,
            urgency="LOW",
            safety_hazard=False,
            customer_question=None,
            needs_human=False,
            confidence=0.97,
        )

    # 4. Customer question (route to RAG)
    question_text = None
    if _matches_any(text, _QUESTION_PATTERNS):
        # Extract the sentence containing the question if multiple sentences exist.
        parts = [p.strip() for p in re.split(r"(?<=[.?!])\s+", text) if p.strip()]
        q_parts = [p for p in parts if _matches_any(p, _QUESTION_PATTERNS)]
        question_text = q_parts[0] if q_parts else text.strip()

    # 5. Ambiguous time slot -> do not guess, pass to human
    if is_ambiguous:
        return ExtractedRepairDetails(
            language=language,
            intent="UNCLEAR",
            appliance=appliance,
            problem_description=text.strip(),
            address_landmark=landmark,
            preferred_time_slot=None,
            raw_time_preference=raw_time,
            is_time_ambiguous=True,
            urgency="LOW",
            safety_hazard=False,
            customer_question=question_text,
            needs_human=True,
            confidence=0.62,
        )

    if question_text and not slot:
        return ExtractedRepairDetails(
            language=language,
            intent="QUESTION",
            appliance=appliance,
            problem_description=text.strip(),
            address_landmark=landmark,
            preferred_time_slot=None,
            raw_time_preference=raw_time,
            is_time_ambiguous=False,
            urgency="LOW",
            safety_hazard=False,
            customer_question=question_text,
            needs_human=False,  # RAG decides whether to answer or escalate
            confidence=0.91,
        )

    intent = "RESCHEDULE_DETAILS" if call_status == "RESCHEDULE" else "CONFIRM_DETAILS"
    return ExtractedRepairDetails(
        language=language,
        intent=intent,
        appliance=appliance,
        problem_description=text.strip() or None,
        address_landmark=landmark,
        preferred_time_slot=slot,
        raw_time_preference=raw_time,
        is_time_ambiguous=False,
        urgency="MEDIUM",
        safety_hazard=False,
        customer_question=question_text,
        needs_human=False,
        confidence=0.93 if (appliance and (slot or landmark)) else 0.78,
    )


def build_extraction_chain(settings: Settings) -> Runnable:
    """Return a LangChain runnable: Prompt -> LLM (real or offline mock) -> ExtractedRepairDetails."""
    if settings.llm_provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("LLM_PROVIDER=openai requires OPENAI_API_KEY in .env")
        from langchain_openai import ChatOpenAI

        llm = ChatOpenAI(model=settings.openai_model, temperature=0, api_key=settings.openai_api_key)
        return DETAIL_EXTRACTION_PROMPT | llm.with_structured_output(ExtractedRepairDetails)

    if settings.llm_provider == "gemini":
        if not settings.google_api_key:
            raise RuntimeError("LLM_PROVIDER=gemini requires GOOGLE_API_KEY in .env")
        from langchain_google_genai import ChatGoogleGenerativeAI

        llm = ChatGoogleGenerativeAI(model=settings.gemini_model, temperature=0, google_api_key=settings.google_api_key)
        return DETAIL_EXTRACTION_PROMPT | llm.with_structured_output(ExtractedRepairDetails)

    return DETAIL_EXTRACTION_PROMPT | RunnableLambda(_mock_structured_extract).with_config({"run_name": "MockStructuredLLM"})

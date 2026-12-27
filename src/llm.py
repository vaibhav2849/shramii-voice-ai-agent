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
                "2. If time is vague OR does not match one exact 2-hour slot (e.g., 'sometime after lunch, maybe', '11 se 2', '10 to 12'), set preferred_time_slot=null, raw_time_preference=<phrase>, is_time_ambiguous=true, needs_human=true.\n"
                "3. Never blindly copy the booked appliance if the customer mentions a DIFFERENT appliance or an unsupported item (e.g., door/darwaja, furniture, vehicle, plumbing). Set appliance=<actual mentioned item>, unsupported_item=true (if non-serviced), appliance_mismatch=true (if different from booked), and needs_human=true.\n"
                "4. Extract locality/landmark even if given between commas without 'near' (e.g., 'TAGORE TOWN').\n"
                "5. Burning smell, smoke, sparks, or electric shock => intent='EMERGENCY', urgency='EMERGENCY', safety_hazard=true, needs_human=true.\n"
                "6. 'Do not call me again' / 'call mat karo' => intent='DND_OPT_OUT'.\n"
                "7. Contradicting a confirmation ('actually I will not be home') => intent='CANCEL_CONTRADICTION'.\n"
                "8. Never guess repair prices or unmentioned details."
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

_APPLIANCE_PATTERNS: list[tuple[str, list[str]]] = [
    ("AC", [r"\bac\b", r"\bair\s*conditioner\b", r"\baircon\b", "एसी"]),
    ("Washing Machine", [r"\bwashing\s*machine\b", r"\bwasher\b", "वॉशिंग मशीन"]),
    ("Refrigerator", [r"\bfridge\b", r"\brefrigerator\b", r"\bfreezer\b", "फ्रिज"]),
    ("Microwave", [r"\bmicrowave\b", r"\boven\b", r"\botg\b", "माइक्रोवेव"]),
    ("Geyser", [r"\bgeyser\b", r"\bwater\s*heater\b", r"\bheater\b", "गीज़र", "गीजर"]),
    ("RO Water Purifier", [r"\bro\b", r"\bwater\s*purifier\b", r"\baquaguard\b", r"\bkent\b", "आरओ"]),
]

# Non-serviced household/other items so we never misclassify e.g. "darwaja" as "AC".
_UNSUPPORTED_ITEM_PATTERNS: list[tuple[str, list[str]]] = [
    ("Door", [r"\bdoor\b", r"\bdarwaj[ae]\b", r"\bdarwaz[ae]\b", "दरवाजा", "दरवाज़ा"]),
    ("Window", [r"\bwindow\b", r"\bkhidki\b", "खिड़की"]),
    ("Lock", [r"\block\b", r"\btala\b", "ताला"]),
    ("Plumbing/Pipe", [r"\bpipe\b", r"\btap\b", r"\bnal\b", r"\bplumbing\b", "नल", "पाइप"]),
    ("Furniture", [r"\bsofa\b", r"\bchair\b", r"\bkursi\b", r"\btable\b", r"\bbed\b", r"\balmari\b", r"\bcupboard\b", "कुर्सी", "अलमारी"]),
    ("Fan/Electrical", [r"\bfan\b", r"\bpankha\b", r"\bbulb\b", r"\btube\s*light\b", r"\bswitch\b", "पंखा"]),
    ("Wall/Civil", [r"\bwall\b", r"\bdeewar\b", r"\bpaint\b", r"\bceiling\b", r"\btile\b", "दीवार"]),
    ("TV", [r"\btv\b", r"\btelevision\b", "टीवी"]),
    ("Laptop/Phone", [r"\blaptop\b", r"\bmobile\b", r"\bphone\b"]),
    ("Vehicle", [r"\bcar\b", r"\bbike\b", r"\bscooter\b"]),
]

_NON_LANDMARK_WORDS = {
    "ac", "fridge", "refrigerator", "washing", "machine", "microwave", "geyser", "ro",
    "kharab", "hogya", "ho", "gaya", "nahi", "nhi", "problem", "issue", "broken", "leak",
    "leaking", "cooling", "heating", "noise", "awaz", "smell", "burning", "smoke", "please",
    "tomorrow", "kal", "today", "aaj", "mera", "meri", "mere", "hai", "theek", "works",
    "reschedule", "cancel", "confirm", "visit", "slot", "between", "from", "keep", "send",
    "darwaja", "darwaza", "door", "window", "khidki", "pipe", "tap", "nal", "fan", "pankha",
    "sofa", "chair", "table", "bed", "lock", "tala", "tv", "laptop", "mobile", "phone", "car", "bike",
    "hi", "hello", "actually", "will", "not", "home", "come", "sometime", "after", "lunch", "maybe",
    "how", "much", "cost", "repair", "call", "again", "do", "dont", "mat", "karo",
}


def _pattern_matches(text: str, pattern: str) -> bool:
    if pattern.startswith("\\b") or "\\" in pattern:
        return bool(re.search(pattern, text, flags=re.IGNORECASE))
    return pattern in text


def _detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    hinglish_markers = [
        "nahi", "nhi", "kar", "do", "mera", "meri", "mere", "hai", "se", "ke", "paas",
        "mat", "badboo", "baje", "ghar", "kitna", "kharab", "hogya", "gaya", "darwaja",
        "darwaza", "awaz", "aaj", "kal", "chahiye", "bhai", "thik", "theek",
    ]
    lower_tokens = set(re.findall(r"[a-z]+", text.lower()))
    if len(lower_tokens.intersection(hinglish_markers)) >= 2:
        return "hinglish"
    return "en"


def _matches_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text, flags=re.IGNORECASE) for p in patterns)


def _extract_time_slot(text: str) -> tuple[str | None, str | None, bool]:
    """Return (canonical_slot, raw_phrase, is_ambiguous).

    Only exact 2-hour operating windows map to canonical slots:
      09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00.
    Any vague phrase ('after lunch, maybe') OR non-standard/3-hour range
    ('11 se 2', '10 to 12', '5 se 7') is preserved in `raw_phrase` and
    flagged `is_ambiguous=True` so we NEVER silently ignore it.
    """
    lower = text.lower()
    slot_patterns = [
        ("09:00-11:00", r"(?<!\d)(0?9(?::00)?\s*(?:to|-|से|\bse\b)\s*11(?::00)?\s*(?:am|बजे)?)(?!\d)"),
        ("11:00-13:00", r"(?<!\d)(11(?::00)?\s*(?:to|-|से|\bse\b)\s*(?:1|13)(?::00)?\s*(?:pm|बजे)?)(?!\d)"),
        ("14:00-16:00", r"(?<!\d)((?:2|14)(?::00)?\s*(?:to|-|से|\bse\b)\s*(?:4|16)(?::00)?\s*(?:pm|बजे)?)(?!\d)"),
        ("16:00-18:00", r"(?<!\d)((?:4|16)(?::00)?\s*(?:to|-|से|\bse\b)\s*(?:6|18)(?::00)?\s*(?:pm|बजे)?)(?!\d)"),
    ]
    for canonical, pat in slot_patterns:
        m = re.search(pat, lower)
        if m:
            return canonical, m.group(1).strip(), False

    # Catch non-standard or wider numeric ranges like "11 se 2", "10 to 12", "3-6 pm".
    custom_range = re.search(
        r"(?<!\d)(\d{1,2}(?::\d{2})?\s*(?:am|pm)?\s*(?:to|-|से|\bse\b)\s*\d{1,2}(?::\d{2})?\s*(?:am|pm|बजे)?)(?!\d)",
        lower,
    )
    if custom_range:
        return None, custom_range.group(1).strip(), True

    for pat in _AMBIGUOUS_TIME_PATTERNS:
        m = re.search(pat, lower)
        if m:
            return None, text.strip(), True
    return None, None, False


def _extract_landmark(text: str) -> str | None:
    # 1. Explicit prepositional landmarks (English & Hindi)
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

    # 2. Comma-separated locality / area name (e.g., "MERA DARWAJA KHARAB HOGYA, TAGORE TOWN, 11 SE 2")
    for part in text.split(","):
        candidate = part.strip(" .;-")
        if not (3 <= len(candidate) <= 45):
            continue
        # Skip time ranges or numeric-only clauses
        if re.search(r"\d\s*(?:to|-|से|\bse\b)\s*\d", candidate, flags=re.IGNORECASE):
            continue
        tokens = re.findall(r"[a-z]+", candidate.lower())
        if not tokens or len(tokens) > 5:
            continue
        if any(t in _NON_LANDMARK_WORDS for t in tokens):
            continue
        # Normalize ALL-CAPS like "TAGORE TOWN" -> "Tagore Town"
        return candidate.title() if candidate.isupper() else candidate
    return None


def _extract_appliance_info(text: str, default_appliance: str | None) -> tuple[str | None, bool, bool]:
    """Return (appliance_label, unsupported_item, appliance_mismatch).

    Checks word-boundary patterns for known appliances first, then unsupported
    items (e.g., door/darwaja). Only falls back to `default_appliance` when the
    message mentions no item at all.
    """
    for label, patterns in _APPLIANCE_PATTERNS:
        if any(_pattern_matches(text, p) for p in patterns):
            mismatch = bool(default_appliance and label.lower() != default_appliance.lower())
            return label, False, mismatch

    for label, patterns in _UNSUPPORTED_ITEM_PATTERNS:
        if any(_pattern_matches(text, p) for p in patterns):
            return label, True, True

    return default_appliance, False, False


def _mock_structured_extract(prompt_value: Any) -> ExtractedRepairDetails:
    """Parse formatted ChatPromptValue offline while honoring the real LangChain chain."""
    human_text = prompt_value.to_messages()[-1].content
    appliance_m = re.search(r"Booked appliance:\s*(.*)", human_text)
    status_m = re.search(r"Calling step outcome:\s*(.*)", human_text)
    msg_m = re.search(r"Customer follow-up message:\s*(.*)", human_text, flags=re.DOTALL)

    default_appliance = appliance_m.group(1).strip() if appliance_m else None
    call_status = status_m.group(1).strip() if status_m else "CONFIRM"
    text = msg_m.group(1).strip() if msg_m else ""

    language = _detect_language(text)
    appliance, unsupported_item, appliance_mismatch = _extract_appliance_info(text, default_appliance)
    landmark = _extract_landmark(text)
    slot, raw_time, is_ambiguous = _extract_time_slot(text)

    # 1. DND opt-out check (highest compliance priority)
    if _matches_any(text, _DND_PATTERNS):
        return ExtractedRepairDetails(
            language=language,
            intent="DND_OPT_OUT",
            appliance=None,
            problem_description=None,
            address_landmark=None,
            preferred_time_slot=None,
            raw_time_preference=None,
            is_time_ambiguous=False,
            urgency="LOW",
            safety_hazard=False,
            unsupported_item=False,
            appliance_mismatch=False,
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
            unsupported_item=unsupported_item,
            appliance_mismatch=appliance_mismatch,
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
            unsupported_item=False,
            appliance_mismatch=False,
            customer_question=None,
            needs_human=False,
            confidence=0.97,
        )

    # 4. Customer question (route to RAG)
    question_text = None
    if _matches_any(text, _QUESTION_PATTERNS):
        parts = [p.strip() for p in re.split(r"(?<=[.?!])\s+", text) if p.strip()]
        q_parts = [p for p in parts if _matches_any(p, _QUESTION_PATTERNS)]
        question_text = q_parts[0] if q_parts else text.strip()

    # 5. Unsupported item, appliance mismatch, OR ambiguous/non-standard time slot -> human handoff!
    if unsupported_item or appliance_mismatch or is_ambiguous:
        conf = 0.55 if (unsupported_item and is_ambiguous) else 0.62
        return ExtractedRepairDetails(
            language=language,
            intent="UNCLEAR",
            appliance=appliance,
            problem_description=text.strip(),
            address_landmark=landmark,
            preferred_time_slot=slot,
            raw_time_preference=raw_time,
            is_time_ambiguous=is_ambiguous,
            urgency="LOW",
            safety_hazard=False,
            unsupported_item=unsupported_item,
            appliance_mismatch=appliance_mismatch,
            customer_question=question_text,
            needs_human=True,
            confidence=conf,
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
            unsupported_item=False,
            appliance_mismatch=False,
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
        unsupported_item=False,
        appliance_mismatch=False,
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

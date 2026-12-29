"""Normalize Roman Hindi symptoms for the English index without choosing a tool."""

from collections import defaultdict
from functools import lru_cache
import re

from data.campus import BASE, SERVICES

# Keep descriptions of observations separate from explanations or recommended fixes.
# Require both a domain term and a specific symptom. Never translate a bare service.
ROMAN_HINDI = re.compile(
    r"\b(?:hai|hain|tha|thi|nahi|nhi|ni|gaya|gayi|gyi|raha|rha|rahi|rhi|"
    r"kiye|kiya|dikh|karu|abhi|wapas|vaapas|khaali|khali|gaye|gya|mere|"
    r"mera|meri|mujhe|karna|kardi|krdi|paise|fir|phir|lekin|hua|hota|karo|"
    r"baar|wapis|mil[aie]?|diya|naye|gya|rhe|karne|dene|jata|waqt|mana)\b"
)
# Match the negation with the action it modifies. A bare "nahi" in some other
# clause ("exam nahi hai") is not evidence of a failed submission.
NEGATION = r"(?:nahi|nhi|ni|nahin)"
MISSING = rf"(?:gayab|missing|absent|{NEGATION} (?:aa|aya|aaya|ayi|aayi|mil\w*|dikh\w*|dikha\w*)|dikh\w* (?:hi )?{NEGATION})"
BLOCKED = rf"(?:atka|atki|ruk gaya|stuck|fail\w*|{NEGATION} (?:ho\w*|hu\w*|chal\w*|lag\w*)|reject\w*)"

PHRASES = (
    (
        r"lecture|class",
        r"present|faculty|teacher|sir",
        r"absent|attendance missing",
        "Lecture attendance register incorrectly marks me absent",
    ),
    (
        r"transcripts?",
        r"request|order|application",
        rf"(?:record|status|application) (?:{NEGATION}|missing|gayab)",
        "Transcript request record missing",
    ),
    (
        r"exam|paper|examination",
        r"form|registration|application",
        rf"(?:save|submit|submission|registration|form) (?:hi )?{BLOCKED}",
        "Exam registration form fails at submission",
    ),
    (
        r"elective|subject|course",
        r"enrol\w*|add|register\w*",
        BLOCKED,
        "Course enrolment cannot register a subject",
    ),
    (
        r"projector|projection",
        r"slides?|presentation|screen|display",
        rf"blank|{MISSING}",
        "Auditorium projector screen does not display the presentation",
    ),
    (
        r"cuims|portal|programme",
        r"circular|notices?|announcement\w*",
        MISSING,
        "CUIMS notices missing from the student portal",
    ),
    (
        r"hostel|residence",
        r"bed|room number|allotment|allocation",
        MISSING,
        "Hostel room allocation missing from the residence portal",
    ),
    (
        r"3d|fabrication",
        r"print\w*",
        BLOCKED,
        "3D printing lab print job stuck and cannot start",
    ),
    (
        r"help desk|support (?:counter|desk)",
        r"request|complaint|queue|ticket",
        rf"(?:number|token) (?:mil hi )?(?:{NEGATION}|track {NEGATION})",
        "Student help desk request has no queue number",
    ),
    (
        r"exam|rechecking|marks|grade\w*",
        r"result\w*",
        rf"(?:update\w*|change\w*) {NEGATION}|purane|purana|{MISSING}",
        "Exam results missing updated marks",
    ),
    (
        r"waiver|concession|discount",
        r"invoice|bill|tuition|fees?",
        rf"(?:bill|invoice) (?:abhi bhi )?(?:pura|poora|full)|(?:discount|waiver) {NEGATION} lag\w*",
        "Fee concessions discount missing from tuition invoice",
    ),
    (
        r"coding|programming",
        r"lab|practical|compiler",
        rf"output {MISSING}|run {BLOCKED}|build {BLOCKED}",
        "Programming practical lab cannot run the program",
    ),
    (
        r"uniform|dress",
        r"counter|slip|token|collection",
        BLOCKED,
        "Uniform collection token fails at issue counter",
    ),
    (
        r"uni|university",
        r"login|sign in",
        r"wapis|wapas|loop",
        "CUIMS sign in returns to login screen",
    ),
    (
        r"fees?|tuition|payment|paise|paisa",
        r"(?:kat|kut|deduct\w*|debit\w*|pay(?:ment)? (?:ho|kar|ki)|bhar di|paid|cut)\b",
        r"due|pending|unpaid|baki|baaki|balance|dobara|outstanding|update nahi",
        "Bank debited tuition payment but fee balance still shows unpaid",
    ),
    (
        r"library|book|kitab|kitaab",
        r"(?:wa+pas|vapas|return\w*|jama)\b",
        r"issued?|account|fine|naam|hati|record|penalty|chadh|outstanding|charge",
        "Library book returned but still listed on my account",
    ),
    (
        r"admit card|hall ticket|exam pass",
        r"download\w*|save\w*|pdf",
        r"khali|khaali|blank|safed|white|kuch likha|empty",
        "Downloaded exam admit card PDF is blank",
    ),
    (
        r"biometric|angutha|thumb|finger\w*",
        r"scan\w*|punch\w*|lagaya|green",
        r"absent|missing|nahi|nhi|ni",
        "Biometric fingerprint punch attendance problem",
    ),
    (
        r"hostel|dorm",
        r"wifi|wi fi|internet|net",
        r"disconnect\w*|slow|drop\w*|gayab|kamzor|band|nahi chal\w*",
        "Hostel Wi-Fi connection problem",
    ),
    (
        r"lab|practical",
        r"pc|computer\w*|lan|wired|ethernet",
        r"connection|internet|net|network",
        "Computer lab network connectivity problem",
    ),
    (
        r"cuims",
        r"login|sign in|password|pwd",
        r"loop|wapis|wapas|nahi|nhi|error|baar baar",
        "Student CUIMS sign in fails",
    ),
    (
        r"mess|canteen",
        r"meal|khana|lunch|dinner|pass|card",
        r"mana|reject\w*|nahi|nhi|denied",
        "Mess entitlement card rejected at meal check-in",
    ),
    (
        r"library|journal|research paper",
        r"article|journal|research paper",
        r"ghar|bahar|subscription|paise|off campus",
        "Digital library journal access problem off campus",
    ),
)


def translated_symptom(text):
    words = re.sub(r"[^\w]+", " ", text.casefold()).strip()
    if not ROMAN_HINDI.search(words):
        return None
    if re.search(
        r"\b(?:not debited|not deducted|nahi kate|nhi kate|kat[eai]? nahi|"
        r"return nahi|wapas nahi|preview bhi blank|never paid|nahi kiya|nahi diya|nahi aayi thi|nhi kata|nahi kata|not paid|not returned|nahi kati)\b",
        words,
    ):
        return None
    if re.search(
        r"\b(?:pay\w*|return\w*|jama|debit\w*|punch\w*) (?:nahi|nhi|ni) (?:hua|hui)\b",
        words,
    ):
        return None
    translations = []
    for domain, action, effect, description in PHRASES:
        if all(
            re.search(r"\b(?:" + part + r")\b", words)
            for part in (domain, action, effect)
        ):
            translations.append(description)
    if len(translations) != 1:
        return None
    details = []
    if re.search(r"\b(?:raat|night|sham|shaam)\b", words):
        details.append("at night")
    if re.search(r"\bpreview (?:sahi|theek|thik|ok|fine)\b", words):
        details.append("preview works")
    if re.search(r"\b(?:previous|purane|pichle) semester\b", words):
        details.append("previous semester")
    return " ".join([translations[0], *details])


@lru_cache(maxsize=1)
def vocabulary():
    """Use public vocabulary only. Never learn corrections from private reports."""
    text = (BASE / "university_scenarios.psv").read_text(encoding="utf8").lower()
    words = set(re.findall("[a-z]{5,}", text))
    words.update(
        "wifi ethernet connected disconnected internet dropping biometric attendance updated assignment missing synced".split()
    )
    by_deletion = defaultdict(set)
    for word in words:
        for i in range(len(word)):
            by_deletion[word[:i] + word[i + 1 :]].add(word)
    return words, by_deletion


@lru_cache(maxsize=2048)
def correction(token):
    words, by_deletion = vocabulary()
    if token in words:
        return token
    possibilities = set(by_deletion.get(token, ()))
    for i in range(len(token)):
        shorter = token[:i] + token[i + 1 :]
        if shorter in words:
            possibilities.add(shorter)
        if i:
            swap = token[: i - 1] + token[i] + token[i - 1] + token[i + 1 :]
            if swap in words:
                possibilities.add(swap)
    return next(iter(possibilities)) if len(possibilities) == 1 else token


# The ticket suffix can be purely alphabetic. Exclude it from both the decision
# to rewrite and the rewrite itself, even in a question containing other errors.
WORD = re.compile(r"(?<!INC-)(?<!HIST-)(?<!LIVE-)(?<!SOP-)\b[a-z]{5,24}\b", re.I)


def repair_spelling(query):
    # Do not change IDs, numbers, the stored user text, or structured filters.
    # Require two independent misspellings before changing an otherwise valid query.
    tokens = set(WORD.findall(query))
    changed = {
        word: correction(word.lower())
        for word in tokens
        if correction(word.lower()) != word.lower()
    }
    if len(changed) < 2:
        return query
    return WORD.sub(lambda m: changed.get(m[0], m[0]), query)


def explicit_service(query):
    """Use a single explicit service phrase as a consistency check on investigation hits."""
    normalized = re.sub(r"[^a-z0-9]+", " ", query.lower())
    services = {
        row["name"]
        for row in SERVICES
        if re.search(
            r"\b"
            + re.escape(
                re.sub(r"[^a-z0-9]+", " ", row["name"].lower()).removesuffix("s")
            )
            + r"s?\b",
            normalized,
        )
    }
    phrases = {
        "Exam portal": r"exam(?:ination)? (?:registration|application|form)",
        "Lecture attendance": r"lecture.*(?:absent|attendance|roll call)",
        "Learning platform": r"learning (?:site|platform|portal)|lms",
        "Fee concessions": r"(?:fee|tuition) (?:discount|waiver|concessions?)",
    }
    services.update(
        k for k, v in phrases.items() if re.search(r"\b(?:" + v + r")\b", normalized)
    )
    return next(iter(services)) if len(services) == 1 else None

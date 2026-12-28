"""Normalize Roman Hindi symptoms for the English index without choosing a tool."""

import re

# Keep descriptions of observations separate from explanations or recommended fixes.
# Require both a domain term and a specific symptom. Never translate a bare service.
ROMAN_HINDI = re.compile(
    r"\b(?:hai|hain|tha|thi|nahi|nhi|ni|gaya|gayi|gyi|raha|rha|rahi|rhi|"
    r"kiye|kiya|dikh|karu|abhi|wapas|vaapas|khaali|khali|gaye|gya|mere|"
    r"mera|meri|mujhe|karna|kardi|krdi|paise|fir|phir|lekin|hua|hota|karo)\b"
)
PHRASES = (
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
        r"loop|wapis|nahi|nhi|error|baar baar",
        "Student CUIMS sign in fails",
    ),
    (
        r"mess|canteen",
        r"meal|khana|lunch|dinner|pass|card",
        r"mana|reject\w*|nahi|nhi|denied",
        "Mess meal access denied",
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
        r"return nahi|wapas nahi|preview bhi blank|never paid|nahi kiya|nahi diya|nahi hui|nahi hua|nahi aayi thi|nhi kata|nahi kata|not paid|not returned|nahi kati)\b",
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

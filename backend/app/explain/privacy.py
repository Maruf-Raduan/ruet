"""Checks a text before it goes to a caller: nothing about anybody else, no invented numbers,
and no promise that somebody will get in touch."""

import re
import unicodedata

_ACCOUNT = re.compile(r"\b[A-Z]{2}-\d{3,}\b")
_PHONE = re.compile(r"01[\dX]{3}-?\d{6}")
_NUMBER = re.compile(r"\d[\d,]*")
SMALL_NUMBER = 100  # Counts, minutes and clock times are not worth checking

# "We will contact you" in three ways of writing. The polite "apni jogajog korben" is fine: it
# tells the customer what to do.
_PROMISE = re.compile(
    r"\b(?:we|bank|branch|team|officer|someone|somebody)(?:'ll| will| shall| is going to)"
    r" (?:\w+ )?(?:contact|call|phone|reach|inform|notify|update|message|write to|get back|let you"
    r"|be in touch|get in touch)\b"
    r"|\byou(?:'ll| will) (?:be (?:contacted|called|informed|notified)|hear from)\b"
    r"|\b(?:jogajog|call|phone|inform) kor(?:be|bo)\b"
    r"|\b(?:janabo|janano hobe|janiye (?:debo|dibo))\b"
    r"|(?:যোগাযোগ|কল|ফোন|অবহিত) কর(?:বে|বো|ব|া হবে)(?![\u0980-\u09ff])"
    r"|জানাব(?:ো|ে)?(?![\u0980-\u09ff])|জানানো হবে|জানিয়ে দে(?:ব|বো|বে)(?![\u0980-\u09ff])",
    re.IGNORECASE,
)


def plain_digits(text: str) -> str:
    """Bangla and other digits become 0 to 9."""
    return "".join(
        str(unicodedata.digit(char)) if char.isdigit() and not char.isascii() else char
        for char in text
    )


def numbers_in(text: str) -> set[int]:
    found = (match.replace(",", "") for match in _NUMBER.findall(plain_digits(text)))
    return {int(number) for number in found if number}


def problems_in(
    text: str, *, own_accounts: set[str], other_names: set[str], allowed_numbers: set[int]
) -> list[str]:
    plain = plain_digits(text)
    problems = []
    foreign = {name for name in _ACCOUNT.findall(plain) if not name.startswith("TX-")}
    if foreign - own_accounts:
        problems.append("names an account of somebody else")
    if _PHONE.search(plain):
        problems.append("contains a phone number")
    if any(name.lower() in plain.lower() for name in other_names if len(name) > 3):
        problems.append("names another person")
    without_ids = re.sub(r"\b[A-Z]{1,3}-[\w-]+", "", plain)
    unknown = {n for n in numbers_in(without_ids) if n >= SMALL_NUMBER} - allowed_numbers
    if unknown:
        problems.append("contains a number that isn't in the facts")
    if _PROMISE.search(plain.replace("\u2019", "'")):
        problems.append("promises that somebody will get in touch, which we don't know")
    return problems


def script_problem(text: str, language: str) -> str | None:
    """Banglish and English use plain Latin letters, and Bangla mostly its own."""
    bangla = sum(1 for char in text if "\u0980" <= char <= "\u09ff")
    latin = sum(1 for char in text if char.isascii() and char.isalpha())
    # Letters (L) and marks (M): Bangla vowel signs are marks.
    accented = any(not char.isascii() and unicodedata.category(char)[0] in "LM" for char in text)
    wrong = latin > bangla if language == "BANGLA" else accented
    return f"is not written properly in {language}" if wrong else None

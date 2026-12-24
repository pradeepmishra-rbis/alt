"""The evidence check: ordinary code, no model. Every figure in an answer must come from a record or a document."""

import re
from datetime import date, datetime
from decimal import Decimal

UUID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)
REFERENCE = re.compile(r"\b(?:SUB|BRK|AI)-\d+\b", re.I)
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
MOMENT = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)?")
# Amounts, percentages, references, ISO dates, and any number written like an amount
FACT = re.compile(
    r"\$\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?%|\b(?:SUB|BRK|AI)-\d+\b|\b\d{4}-\d{2}-\d{2}\b|"
    r"\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d+\.\d{2}\b",
    re.I,
)
SPELLED = re.compile(r"(\d[\d,]*(?:\.\d+)?)[ -]?(thousand|million|billion|[kmb]n?)\b", re.I)
SIZES = {"t": 1_000, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def _in_digits(text: str) -> str:
    """$1.5 million becomes $1500000, so that it cannot pass for the 1.5 in some other record."""
    return SPELLED.sub(lambda m: f"{Decimal(m[1].replace(',', '')) * SIZES[m[2][0].lower()]:.2f}", text)


def _plain(value: str) -> str:
    try:
        return format(Decimal(value).normalize(), "f")
    except ArithmeticError:
        return value.upper()


def unsupported(text: str, evidence: list[str]) -> list[str]:
    """Amounts, percentages, dates and references in the text that no evidence contains."""
    known: set[str] = set()
    for item in evidence:
        known |= {r.upper() for r in REFERENCE.findall(item)} | set(ISO_DATE.findall(item))
        known |= {d.isoformat() for d in dates(item)}
        # Parts of an identifier or of a time are not figures.
        rest = _in_digits(REFERENCE.sub(" ", MOMENT.sub(" ", UUID.sub(" ", item))))
        known |= {_plain(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", rest)}
    found = [m for m in FACT.findall(_in_digits(text)) if _plain(re.sub(r"[$,%]", "", m)) not in known]
    return found + [d.isoformat() for d in sorted(dates(ISO_DATE.sub(" ", text))) if d.isoformat() not in known]


# Dates

DATE = re.compile(
    r"\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?,?\s+\d{4}|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|"
    r"\d{1,2}/\d{1,2}/\d{4}"
)


def as_date(value: str) -> date | None:
    plain = re.sub(r"(?<=\d)(?:st|nd|rd|th)|[.,]", "", value.strip())
    for form in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(re.sub(r"\s+", " ", plain), form).date()
        except ValueError:
            continue
    return None


def dates(text: str) -> set[date]:
    return {d for d in map(as_date, DATE.findall(text)) if d}

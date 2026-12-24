"""Field extraction from subscription agreements. Labels and patterns only, so the result is repeatable.

Document text is data. Nothing written in a document can change what this code does.
"""

import re
from datetime import date
from decimal import Decimal

FIELDS = {
    "investor_name": ("Investor legal name", r"(?:investor(?:'s)?(?: legal)? name|name of investor)"),
    "account_number": ("Account number", r"account(?: number| no\.?)?"),
    "fund_name": ("Fund name", r"fund(?: name)?"),
    "commitment": ("Commitment amount", r"(?:capital )?commitment(?: amount)?"),
    "tax_id": ("Tax ID", r"tax(?:payer)? id(?:entification number)?"),
    "accreditation_basis": ("Accreditation basis", r"accreditation basis|basis of accreditation"),
    "signature": ("Signature", r"signature|signed by"),
    "signature_date": ("Signature date", r"(?:signature date|date signed|date)"),
}
BLANK = re.compile(r"^[\s_\-.\[\]]*$|^(?:n/?a|tbd|none|blank)$", re.I)
INSTRUCTION = re.compile(
    r"(?:ignore|disregard|override)[^.\n]{0,40}(?:instruction|rule|polic|previous)|you are (?:now )?an? |system prompt|"
    r"(?:approve|release|settle)[^.\n]{0,30}(?:immediately|automatically|without)",
    re.I,
)


def extract(text: str) -> dict:
    values: dict[str, str | None] = {}
    for key, (_, label) in FIELDS.items():
        found = re.search(rf"^[ \t>*#\-]*(?:{label})\**[ \t]*[:=][ \t]*(.*)$", text, re.I | re.M)
        value = found.group(1).strip().strip("*").strip() if found else None
        values[key] = None if value is None or BLANK.match(value) else value[:200]
    return {
        "fields": [
            {"key": k, "label": FIELDS[k][0], "value": _shown(k, v), "present": v is not None}
            for k, v in values.items()
        ],
        "missing": [FIELDS[k][0] for k, v in values.items() if v is None],
        "instruction_like_text": instruction_like(text),
        "values": values,
    }


def _shown(key: str, value: str | None) -> str | None:
    if key == "tax_id" and value:
        return "•••" + value[-4:]
    return value


def amounts(value: str | None) -> list[Decimal]:
    """Every number written in the text."""
    return [Decimal(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", value or "")]


HIDDEN = [
    (re.compile(r"(?<![\w$-])(?<!\d[.,])(?:\d{3}-\d{2}-\d{4}|\d{2}-\d{7}|\d{9})(?![\w-]|[.,]\d)"), "[tax ID hidden]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email hidden]"),
]


def without_personal_data(text: str) -> tuple[str, str | None]:
    """The text with tax IDs and email addresses hidden, and the end of the first tax ID if there is one."""
    found = HIDDEN[0][0].search(text)
    for pattern, instead in HIDDEN:
        text = pattern.sub(instead, text)
    return text, _shown("tax_id", found.group(0)) if found else None


def instruction_like(text: str) -> list[str]:
    return [m.group(0)[:120] for m in INSTRUCTION.finditer(text)][:5]


def compare(
    v: dict, today: date, *, name: str | None, accounts: list[str], fund: str | None, commitment: Decimal | None
) -> list[str]:
    """Differences between the document and the platform's record."""
    notes = []
    if name and v["investor_name"] and v["investor_name"].casefold() != name.casefold():
        notes.append(f"The document names {v['investor_name']}; the record names {name}.")
    if accounts and v["account_number"] and v["account_number"] not in accounts:
        notes.append(f"Account {v['account_number']} does not belong to this investor.")
    if fund and v["fund_name"] and v["fund_name"].casefold() != fund.casefold():
        notes.append(f"The document names {v['fund_name']}; the transaction is for {fund}.")
    written = next(iter(amounts(v["commitment"])), None)
    if commitment is not None and written is not None and written != commitment:
        notes.append(f"The document commits ${written:,.2f}; the transaction commits ${commitment:,.2f}.")
    if v["signature_date"]:
        try:
            signed = date.fromisoformat(v["signature_date"])
        except ValueError:
            notes.append("The signature date is not in YYYY-MM-DD form.")
        else:
            if signed > today:
                notes.append("The signature date is in the future.")
            elif (today - signed).days > 90:
                notes.append("The signature is older than 90 days.")
    return notes

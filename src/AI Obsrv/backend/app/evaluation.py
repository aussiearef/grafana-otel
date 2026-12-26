"""Deterministic correctness check for the one predefined prompt.

Each expected amount must appear next to wording that gives it the right meaning, so an answer
that contains the right numbers in the wrong roles fails. This is not hallucination detection.
"""

import re
from dataclasses import dataclass

EVALUATION_NAME = "discount_calculation_correctness"
PASS, FAIL, NOT_EVALUATED = "pass", "fail", "not_evaluated"

_FILLER = r"(?:[\w']+\s+){0,3}?"

_ROLES = {
    "final_amount": (
        rf"final\s+{_FILLER}(?:total|amount|price|cost|balance|payment)"
        r"|(?:total|amount|balance)\s+(?:now\s+)?(?:payable|due|to\s+pay|owed)"
        r"|(?:you(?:'ll|\s+will)?|to)\s+(?:only\s+|just\s+|now\s+)?(?:need\s+to\s+|have\s+to\s+)?pay\b"
        r"|(?:new|discounted|reduced|updated)\s+(?:total|price|amount)"
        r"|(?:total|price|amount)\s+after"
        rf"|after\s+{_FILLER}(?:10%\s+)?(?:discount|savings?)"
        rf"|brings?\s+{_FILLER}(?:total|price|amount)"
    ),
    "original_total": (
        rf"(?:original|initial|combined|full|regular|pre-discount|purchase|order)\s+{_FILLER}"
        r"(?:total|price|amount|cost|sum)"
        r"|sub-?total"
        rf"|(?:total|price|amount|cost)\s+{_FILLER}before"
        rf"|before\s+{_FILLER}(?:10%\s+)?(?:discount|savings?)"
        r"|total\s+(?:purchase|cost|price|value)|items?\s+total|\btotals?\b"
    ),
    "discount": r"discount(?!ed)|sav(?:e|ing|ings)\b",
}
# "Final total" must not also count as "total", so the two totals share one scan. The discount is
# scanned separately because "after your discount of $170" names both a total and the discount.
_LABEL_PATTERNS = (
    re.compile("|".join(f"(?P<{r}>{_ROLES[r]})" for r in ("final_amount", "original_total"))),
    re.compile(f"(?P<discount>{_ROLES['discount']})"),
)
_AMOUNT = r"(?<![\d.,])\$?\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(?![\d%]|,\d|\.\d)"
_AMOUNT_PATTERN = re.compile(_AMOUNT)
_MAX_DISTANCE = 220

EXPECTED = {
    "original_total": ("Original total", 1700.0),
    "discount": ("Discount amount", 170.0),
    "final_amount": ("Final amount payable", 1530.0),
}


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    expected: str
    passed: bool


@dataclass(frozen=True)
class Evaluation:
    result: str
    checks: tuple[Check, ...] = ()

    @property
    def score(self) -> float | None:
        if not self.checks:
            return None
        return sum(check.passed for check in self.checks) / len(self.checks)


def _normalise(text: str) -> str:
    text = text.lower().replace("\u2019", "'").replace("\u00a0", " ").replace("\u202f", " ")
    text = re.sub(r"\\[()\[\]]|\\text|[*_`{}\\]", "", text)
    return re.sub(r"[ \t]+", " ", text)


def _amounts(text: str) -> list[tuple[int, int, float]]:
    return [
        (m.start(), m.end(), float(m[1].replace(",", "") + "." + (m[2] or "0")))
        for m in _AMOUNT_PATTERN.finditer(text)
    ]


def _has_amount_in_role(text: str, role: str, expected: float) -> bool:
    labels = [(m.start(), m.end(), m.lastgroup) for p in _LABEL_PATTERNS for m in p.finditer(text)]
    amounts = _amounts(text)

    for start, end, label_role in labels:
        if label_role != role:
            continue

        # "Original total: $1,200 + $350 + $150 = $1,700". The label owns the amounts that follow
        # it until another role takes over, which requires at least one amount in between.
        following = [a for a in amounts if end <= a[0] <= end + _MAX_DISTANCE]
        for index, (_, amount_end, value) in enumerate(following):
            previous_end = following[index - 1][1] if index else None
            if previous_end is not None and any(
                other != role and previous_end <= label_start < amount_end
                for label_start, _, other in labels
            ):
                break
            if value == expected:
                return True

        # "a $170 discount" / "$1,530 is your final amount": same clause, label not followed by
        # its own value.
        preceding = [a for a in amounts if a[1] <= start]
        if preceding and preceding[-1][2] == expected:
            between = text[preceding[-1][1] : start]
            owns_value = re.match(r"\s*(?:\([^)]*\)\s*)?(?::|\||=|is\b|of\b)", text[end:])
            if len(between) <= 30 and not re.search(r"[.;:|,=\n]", between) and not owns_value:
                return True
    return False


def evaluate(text: str) -> Evaluation:
    if not text.strip():
        return Evaluation(NOT_EVALUATED)
    normalised = _normalise(text)
    checks = tuple(
        Check(role, label, f"${amount:,.0f}", _has_amount_in_role(normalised, role, amount))
        for role, (label, amount) in EXPECTED.items()
    )
    return Evaluation(PASS if all(c.passed for c in checks) else FAIL, checks)

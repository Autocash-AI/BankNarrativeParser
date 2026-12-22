import re
from typing import Optional, Tuple

# Bank-specific counterparty rules, run in extract_payor_payee only after the generic payer/payee rules find no name (lowest priority).
# They read the bank's own narrative layout directly, so they need to know the bank (taken from the account name
# prefix: PNC / US / KEY) and the direction (credit/debit). First match wins, in the order below.
#
#   PNC      1  ACH credit/debit received   "Comp Name"  (SEC: CIE bill-pay -> "Cust ID")
#            2  ACH credit return / detail  "RECEIVER NAME"
#            3  Instant payment (RTP)       "ULT DEBTOR NAME", else "DEBTOR NAME"
#            4  Incoming wire               "DEBTOR"
#            5  Outgoing wire (dom./intl)   "CREDITOR"
#   US Bank  6  ACH credit/debit            "COMPANY NAME"
#            7  Incoming Fedwire            "DEBTOR"
#            8  Outgoing Fedwire / FX       "CREDITOR"
#   KeyBank  9  ACH credit                  first 16 characters of the narrative
#            10 Incoming wire               "ORG="
#            11 Outgoing wire               "BNF="
#   Fixed    12 PNC merchant lines (deposit, discount, fee, ...) -> PNC, FDMS settlement, PNC loan payments and analysis fees -> FIXED_NAMES below.
#   PWST     13 RMR remittance (column export) name before "<nnn>_<id> [ref] RMR*IV*"
#            14 ACH with trace (column export) name before "ACH <6 digits> <trace>"
#            15 Funds transfer / cash sweep     name after FROM, glued back where the bank wrapped it ("VISIO N" -> VISION)
#            Accounts with code PWST-... / PCPRM-... (ACCOUNT_CODE_BANKS); the bank is not known yet, so the block is named PWST.

# Fixed counterparty names: (bank or None for any, narrative pattern, name). First match wins, before the rules.
FIXED_NAMES = [
    (None, r"^PNC MERCHANT\b", "PNC"),  # PNC MERCHANT DEPOSIT/DISCOUNT/FEE/INTERCHNG/... 3733...: the bank is the party
    (None, r"\bFDMS\b", "FDMS"),
    ("PNC", r"^PNC BANK-? ?NJ (LOAN|FEE) PMTS", "PNC Loan"),
    ("PNC", r"ACCOUNT ANALYSIS|ANALYSIS (SERV|CHARGE|FEE)", "PNC Analysis Fee"),
]

BANK_RULES = {
    1: "ACH credit/debit received",
    2: "ACH credit return / detail",
    3: "Instant payment (RTP)",
    4: "Incoming wire",
    5: "Outgoing wire (domestic and international)",
    6: "ACH credit/debit",
    7: "Incoming Fedwire",
    8: "Outgoing Fedwire / FX",
    9: "ACH credit",
    10: "Incoming wire",
    11: "Outgoing wire",
    12: "Fixed counterparty names",
    13: "RMR remittance (column export)",
    14: "ACH with trace (column export)",
    15: "Funds transfer / cash sweep",
}

# Rules that run before the generic counterparty fields (Rule 6 in extract_payor_payee), because the field they would lose to is
# wrong for that bank: PWST funds transfers parse "TO DEP XXXX8352" as TO_ACCOUNT, which is our own account, not the counterparty.
# Fixed names (12) too: the generic ENTITY field reads "PNC MERCHANT DEPOSIT 3733..." as the party "PNC".
BEFORE_GENERIC_FIELDS = {12, 15}

# account code prefix -> bank code, for accounts given by code (PWST-19804) instead of by name
ACCOUNT_CODE_BANKS = {"PWST": "PWST", "PCPRM": "PWST"}

# PWST column exports: the name is the first column (padding may be squashed to one space)
#   "REALPAGE, INC.    006_321012    [96926]    RMR*IV*REMITTANCE..."  -> REALPAGE, INC.
#   "REALMANAGE LLC    ACH    261203    12007536661200753666"          -> REALMANAGE LLC
_LEADING_NAME = r"^[\s,]*([A-Z][A-Z0-9&.,'\- ]*?)[\s,]+"
_PWST_RMR = re.compile(_LEADING_NAME + r"\d{3}_\d+\s+(?:\d+\s+)?RMR\*IV\*", re.I)
_PWST_ACH = re.compile(_LEADING_NAME + r"ACH\s+\d{6}\s+\d{10,}\s*$", re.I)
#   "REF 3370813L FUNDS TRANSFER TO DEP XXXX8352 FROM VISIO N 7978 TO 6256 VIA 8352"  -> VISION
#   "REF 3370813L FUNDS TRANSFER TO DEP XXXX8352 FROM WALTE RS TO 6256 VIA 8352"      -> WALTERS
_PWST_SWEEP = re.compile(r"\bFUNDS TRANSFER TO DEP\s+\S+\s+FROM\s+(.+?)(?=\s+\d{3,}|\s+TO\s+\d|\s+VIA\b|\s*$)", re.I)
# the bank wraps the FROM name after 5 characters: "VISIO N", "WALTE RS"
_WRAPPED_AT_5 = re.compile(r"^([A-Z]{5}) ([A-Z]{1,4})\b", re.I)

# a field value ends where the next "LABEL:" starts (or at end of narrative)
_END = r"(?=\s+[A-Z][A-Za-z /#.]*:|\s*$)"
_WIRE_END = r"(?=\s+AC/|\s+[A-Z][A-Z /]{1,10}:|\s*$)"  # AC/ account, or next label (ADDR:, CTY:, DB BNK: ...)
_LEGAL_SUFFIX = re.compile(r"^(INC|LLC|LTD|CORP|CO|LP|LLP|PLC|NA|N\.A)\b", re.I)


def _field(narrative: str, label: str, end: str = _END) -> Optional[str]:
    m = re.search(rf"{label}\s*(.*?){end}", narrative)
    return m.group(1).strip() or None if m else None


def _clean(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    name = re.sub(r"\s+", " ", name).strip(" ,;")
    return name or None


def _fedwire_party(raw: Optional[str]) -> Optional[str]:
    """Fedwire party text is '<account> <NAME>, <ADDRESS...>' - drop the account and the address."""
    if not raw:
        return None
    raw = re.sub(r"^[\d\-/ ]{6,}\s+(?=\D)", "", raw)  # leading account number (digits, dashes)
    raw = re.sub(r"^(?=[A-Z0-9]*\d)[A-Z0-9]{10,}\s+(?=\S)", "", raw)  # leading IBAN / alphanumeric account
    raw = re.sub(r",?\s*NO ADDRESS GIVEN.*$", "", raw, flags=re.I)
    parts = [p.strip() for p in raw.split(",")]
    name = parts[0]
    for p in parts[1:]:  # "Foo, Inc." keeps its legal suffix
        if _LEGAL_SUFFIX.match(p):
            name += ", " + re.split(r"\s", p, 1)[0]
        else:
            break
    return name


def bank_of(account_name: Optional[str]) -> Optional[str]:
    """PNC / US / KEY from the account name prefix, PWST from the account code prefix (ACCOUNT_CODE_BANKS), or None."""
    m = re.match(r"\s*(PWST|PCPRM)\b", str(account_name or ""), re.I)
    if m:
        return ACCOUNT_CODE_BANKS[m.group(1).upper()]
    m = re.match(r"\s*(PNC|US|KEY)", str(account_name or ""), re.I)
    return m.group(1).upper() if m else None


def direction_of(amount: Optional[float], direction: Optional[str] = None) -> Optional[str]:
    """'credit' or 'debit', from an explicit direction or else the sign of the amount."""
    if direction:
        d = direction.strip().lower()
        return {"c": "credit", "cr": "credit", "d": "debit", "dr": "debit"}.get(d, d)  # exports give C / D
    if amount is None:
        return None
    return "credit" if amount > 0 else "debit" if amount < 0 else None


def derive_bank_counterparty(
    bank: Optional[str], direction: Optional[str], narrative: str, bai_description: Optional[str] = None
) -> Tuple[Optional[str], Optional[int]]:
    """Return (counterparty name, rule number from BANK_RULES) or (None, None).

    A rule can match without finding a name, which returns (None, rule number).
    bank is PNC / US / KEY; direction is 'credit' or 'debit'.
    """
    n = re.sub(r"\s+", " ", str(narrative or "")).strip()
    up = n.upper()
    desc = f"{bai_description or ''} {n}".upper()

    for fixed_bank, pat, name in FIXED_NAMES:
        if (fixed_bank is None or fixed_bank == bank) and re.search(pat, n, re.I):
            return name, 12

    if bank == "PNC":
        if up.startswith(("ACH CREDIT RECEIVED", "ACH DEBIT RECEIVED")):
            if re.search(r"SEC: CIE\b", n):
                return _clean(_field(n, "Cust ID:", r"(?=\s+Desc:|\s*$)")), 1
            return _clean(_field(n, "Comp Name:", r"(?=\s+Comp ID:|\s*$)")), 1
        if up.startswith(("ACH CREDIT RETURN DETAIL", "ACH CREDIT DETAIL", "ACH DEBIT DETAIL", "ACH DEBIT RETURN DETAIL")):
            return _clean(_field(n, "RECEIVER NAME:", r"(?=\s+(?:DESC|COMP NAME|BATCH ID):|\s*$)")), 2
        if up.startswith("INSTANT PAYMENT") and direction == "credit":
            ult = _field(n, "ULT DEBTOR NAME:", r"(?=\s+(?:ADDITIONAL INFORMATION|POST DATE/TIME|UETR):|\s*$)")
            if ult:
                return _clean(ult), 3
            return _clean(_field(n, "DEBTOR NAME:", r"(?=\s+DEBTOR ACCOUNT:|\s*$)")), 3
        if "WIRE TRANSFER" in up:
            if direction == "credit":
                return _clean(_field(n, r"\bDEBTOR:", _WIRE_END)), 4
            return _clean(_field(n, r"\bCREDITOR:", _WIRE_END)), 5

    elif bank == "US":
        if up.startswith("ACH "):
            return _clean(_field(n, "COMPANY NAME:", r"(?=\s+SEC CODE:|\s*$)")), 6
        if up.startswith("INCOMING FEDWIRE"):
            return _clean(_fedwire_party(_field(n, r"\bDEBTOR:", r"(?=\s+DEBTOR AGENT:|\s*$)"))), 7
        if up.startswith(("CUSTOMER INITIATED OUTGOING FEDWIRE", "OUTGOING FX")) or "OUTGOING FEDWIRE" in up:
            raw = _field(n, r"\bCREDITOR:", r"(?=\s+(?:CREDITOR REF|CREDITOR AGENT|REMITTANCE|DEBTOR)\b|\s*$)")
            return _clean(_fedwire_party(raw)), 8

    elif bank == "KEY":
        key_end = r"(?=\s+[A-Z][A-Z0-9/ ]{1,12}=|\s*$)"
        if "WIRE" in desc:
            if direction == "credit":
                return _clean(_field(n, r"\bORG=", key_end)), 10
            return _clean(_field(n, r"\bBNF=", key_end)), 11
        if "ACH" in desc and direction == "credit":
            return _clean(n[:16]), 9

    elif bank == "PWST":
        for rx, rule_no in ((_PWST_RMR, 13), (_PWST_ACH, 14)):
            m = rx.search(n)
            if m:
                return _clean(m.group(1)), rule_no
        m = _PWST_SWEEP.search(n)
        if m:
            return _clean(_WRAPPED_AT_5.sub(r"\1\2", m.group(1))), 15

    return None, None

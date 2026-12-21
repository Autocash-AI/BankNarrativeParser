"""PSSI (Pipeline Supply & Service / PSS Industrial Group) tenant rules.

With tenant="pssi" the PSSI rules run first; only when none matches do the generic and PNC bank rules run. Then:
- ALIASES: ACH Comp Names are cut at 16 characters ("SOUTHERN PIPELIN"); map them to the name PSSI books the customer under
  (taken from PSSI's Cpty Name column). The first match wins, so specific prefixes go first.

Use it through BankNarrativeParser.get_counterparties(..., tenant="pssi").
"""
import re
from typing import Optional

from banknarrativeparser.extraction.bank_rules import direction_of

PSSI_TENANTS = {"pssi"}

ALIASES = [(re.compile(rx, re.I), name) for rx, name in [
    (r"^SOUTHERN PIPELIN", "Southern Pipeline Inc"),
    (r"^ATMOS ENERGY", "Atmos Energy Corp"),
    (r"^EOG RESOURCES", "EOG Resources, Inc."),
    (r"^COLUMBIA ?GAS ?TRANS", "ColumbiaGasTransm, LLC"),
    (r"^ANR PIPELINE", "ANR Pipeline Company"),
    (r"^MICHELS CORPORAT", "Michels Corporation"),
    (r"^QUESTAR GAS", "Questar Gas Company"),
    (r"^KJ OILFIELD", "KJ Oilfield Supply dba L&S Supply, Inc"),
    (r"^PRIM RENEWABLE", "PSC Primoris Renewable Energy, Inc."),
    (r"^PRIM DISTRIBUTIO", "Primoris Distribution"),
    (r"^NEVADA GOLD", "Nevada Gold Mines LLC"),
    (r"^CONTINENTAL RESO", "Continental Resources, Inc"),
    (r"^SUNLAND CONSTRUC", "Sunland Construction, Inc."),
    (r"^ARCHROCK", "Archrock Services, L.P."),
    (r"^NICOR GAS", "Nicor Gas Company"),
    (r"^TALLGRASS MLP", "Tallgrass MLP Operations, LLC"),
    (r"^WOOD GROUP USA", "Wood Group USA Inc."),
    (r"^PCL SOLAR", "PCL Solar Constructors USA Inc"),
    (r"^MANHATTAN PIPELI", "Manhattan Pipeline LLC"),
    (r"^NGL WATER", "NGL Water Solutions DJ, LLC"),
    (r"^KS INDUSTRIES", "KS Industries LLC"),
    (r"^OTIS MINNESOTA", "Otis Minnesota Services, LLC"),
    (r"^EIGER OP", "Eiger Operating Company"),
    (r"^BURK ROYALTY", "Burk Royalty Co., Ltd."),
    (r"^HD PUMP", "HD Pump and Supply Inc."),
    (r"^BO ?MAC CONTRACT", "Bo-Mac Contractors, Ltd."),
    (r"^BERG PANAMA", "Berg Pipe Panama City"),
    (r"^BLUE MOUNTAIN EN", "Blue Mountain Energy"),
    (r"^XCEL ENERGY", "XCEL Energy"),
    (r"^ENGIE", "ENGIE"),
    (r"^AVALARA", "Avalara, Inc."),
    (r"^MOUNTRAIL WILLIA", "MWEC"),
    (r"^CHEVRON\b", "Chevron"),
    (r"^WEX HEALTH", "WEX Health"),
]]

# (pattern, reason): group 1 is the party's name. The first match wins.
_RULES = [(re.compile(rx, re.I), reason) for rx, reason in [
    # A payer whose bank sends "OPERATING ACCOUN" as Comp Name (A&B Valve): the payer's name is in Desc.
    (r"\bDESC:\s*(.+?)\s+COMP NAME:\s*OPERATING ACCOUN\b", "Comp Name is OPERATING ACCOUN, party name taken from Desc"),
    # The Bancorp (BANCORPSV) only processes the debit, e.g. for WEX Health: the party is in Cust Name ("WEX HEALTH DBI").
    (r"\bCOMP NAME:\s*BANCORPSV\b.*?\bCUST NAME:\s*(.+?)\s+DATE:",
     "Comp Name is processor BANCORPSV, party name taken from Cust Name"),
]]


def derive_pssi_counterparty(narrative: str, amount: Optional[float] = None, direction: Optional[str] = None) -> Optional[dict]:
    """The result for a narrative a PSSI rule matches, or None to fall back to the generic rules."""
    m, reason = next(((m, r) for rx, r in _RULES if (m := rx.search(narrative or ""))), (None, None))
    if not m:
        return None
    name = m.group(1).strip()
    debit = direction_of(amount, direction) == "debit"
    return {
        "payer": None if debit else name,
        "payee": name if debit else None,
        "counterparty": name,
        "amount": amount,
        "reason": f"PSSI rule: {reason}",
    }


def apply_pssi_rules(result: dict, narrative: str) -> dict:
    """Return the result with PSSI's own name for the counterparty (payer / payee too), or unchanged."""
    old = result.get("counterparty")
    if not old:
        return result
    name = next((alias for rx, alias in ALIASES if rx.search(old)), old)
    if name == old:
        return result
    out = {k: (name if v == old and k in ("payer", "payee") else v) for k, v in result.items()}
    out["counterparty"] = name
    out["reason"] = f"{result.get('reason')}; PSSI name for {old!r}"
    return out

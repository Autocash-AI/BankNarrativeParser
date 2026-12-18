import re


def infer_counterparty(payer, payee, amount, narrative):
    text = (narrative or "").upper()

    # The amount sign is the money direction and wins over keywords: "ACH CREDIT DETAIL" is an outgoing payment (we sent an
    # ACH credit, amount < 0), so the counterparty is the payee (RECEIVER NAME), not the payer (our own COMP NAME).
    # A return reverses the original entry: money comes back from the original payee.
    if amount:
        incoming = amount > 0
        if re.search(r"\bRETURN DETAIL\b|\bRETURN REASON\b", text):
            incoming = not incoming
        return payer if incoming else payee

    # No amount: fall back to the ACH entry keyword.
    if "ACH" in text:
        if "CREDIT" in text:
            return payer
        if "DEBIT" in text:
            return payee

    return None

from banknarrativeparser.route import route_to_parser
from banknarrativeparser.extraction.extract_payer_payee import extract_payor_payee
from banknarrativeparser.extraction.pssi_rules import PSSI_TENANTS, apply_pssi_rules, derive_pssi_counterparty
from banknarrativeparser.util import normalize_spaces
from typing import Optional

class BankNarrativeParser:
    """A parser for bank narratives to extract metadata and counterparties."""

    def parse(self, narrative: str) -> dict:
        """Parses the narrative using the appropriate parser (ach, wire, etc).

        Args:
            narrative: The raw bank narrative string.

        Returns:
            A dictionary containing parsed metadata, extracting specific fields
            based on the narrative format. The 'RAW' input is excluded.
        """
        parsed_result, parser_type = route_to_parser(narrative)
        
        result = parsed_result.copy()
        result["parser_type"] = parser_type
        
        # Remove RAW
        if "RAW" in result:
            del result["RAW"]
        if "raw" in result:
            del result["raw"]
            
        return result

    def get_counterparties(self, narrative: str, amount: Optional[float] = None, bank: Optional[str] = None,
                           direction: Optional[str] = None, bai_description: Optional[str] = None,
                           tenant: Optional[str] = None) -> dict:
        """Extracts counterparties from the narrative.

        Args:
            narrative: The raw bank narrative string.
            amount: The transaction amount (optional), used for inference.
            bank: The bank or account name starting with PNC / US / KEY (optional). With it, the bank-specific
                rules in extraction/bank_rules.py run last, when no other rule finds a name.
            direction: 'credit' or 'debit' (optional), defaults to the sign of the amount.
            bai_description: The BAI code description (optional), used by the KeyBank rules.
            tenant: 'phasewell' (or 'pswl') to run Phasewell's own regex rules last, after the generic rules (extraction/phasewell_rules.py). With it, `bank`
                is the account name or bank code (JPMC, BofA, TD, SS, Banco, FB). 'pssi' runs PSSI's own rules first
                (extraction/pssi_rules.py) and the generic rules only when none matches, then maps PSSI's cut-off ACH names to the
                names PSSI books them under. Default None: generic behaviour.

        Returns:
            A dictionary containing:
                - payer: The payer entity name (if found)
                - payee: The payee entity name (if found)
                - counterparty: The inferred counterparty
                - reason: The logic rule used for inference
            The 'amount' field is excluded from the return value.
        """
        
        # Tenant rules first: the generic rules run only when none of them matches.
        extraction_result = None
        if tenant and tenant.lower() in PSSI_TENANTS:
            extraction_result = derive_pssi_counterparty(narrative, amount, direction)

        if extraction_result is None:
            parsed_result, parser_type = route_to_parser(narrative)
            extraction_result = extract_payor_payee(
                parsed=parsed_result,
                amount=amount,
                narrative=narrative,
                bank=bank,
                direction=direction,
                bai_description=bai_description,
                tenant=tenant,
            )

        if tenant and tenant.lower() in PSSI_TENANTS:
            extraction_result = apply_pssi_rules(extraction_result, narrative)

        # Removeing amount from result
        if "amount" in extraction_result:
            del extraction_result["amount"]
            
        return extraction_result

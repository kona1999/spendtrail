"""
Connector consent disclosures (TC04, ADR 0002 D3).

Per-provider plain-language statements of what a connection accesses, what
SpendTrail stores, and the security posture (secrets held, read-only
requirement). The link API refuses to create a connection without explicit
consent, and the frontend renders these strings on the consent screen so the
disclosure and the enforcement share one source of truth.
"""

from pipeline.connectors.base_connector import KNOWN_PROVIDERS


# Keyed by provider. `read_only` mirrors BaseConnector.requires_read_only_key;
# `stores_secret` mirrors requires_credentials.
DISCLOSURES: dict[str, dict] = {
    "plaid_bank": {
        "title": "Bank account via Plaid",
        "accesses": [
            "Transaction history and account balances for the bank accounts you select",
        ],
        "stores": [
            "An encrypted Plaid access token (read-only, scoped to your selected accounts)",
            "Transactions and balances pulled from your bank",
        ],
        "stores_secret": True,
        "read_only": True,
        "note": "SpendTrail connects via Plaid — you log in to your bank inside "
                "Plaid's interface, never on SpendTrail. SpendTrail requests the "
                "\"transactions\" product only. The \"auth\" (payment initiation), "
                "\"identity\", \"investments\", and \"liabilities\" products are "
                "never requested. SpendTrail cannot initiate payments or transfers.",
    },
    "crypto_wallet": {
        "title": "Crypto wallet (public address)",
        "accesses": [
            "Balances and token holdings at the public wallet address you provide",
            "Public on-chain transaction history for that address",
        ],
        "stores": [
            "The public wallet address",
            "Periodic USD valuations of the holdings (for net worth)",
        ],
        "stores_secret": False,
        "read_only": True,
        "note": "A public address only — no private keys are ever requested, "
                "and SpendTrail can never move or spend your funds.",
    },
    "splitwise": {
        "title": "Splitwise",
        "accesses": [
            "Your shared expenses and the groups you belong to",
            "Your net balance with friends (who owes whom)",
        ],
        "stores": [
            "An access token for your Splitwise account (encrypted at rest)",
            "Your share of expenses as transactions, and balances as net-worth lines",
        ],
        "stores_secret": True,
        "read_only": True,
        "note": "SpendTrail requests read access to import your expenses; it does "
                "not create, edit, or settle expenses on your behalf.",
    },
    "crypto_exchange": {
        "title": "Crypto exchange",
        "accesses": [
            "Your account balances on the exchange",
            "Your trade, deposit, and withdrawal history",
        ],
        "stores": [
            "A READ-ONLY API key for the exchange (encrypted at rest)",
            "Trades as transactions, and balances as net-worth lines",
        ],
        "stores_secret": True,
        "read_only": True,
        "note": "Create a READ-ONLY API key with trading and withdrawal permissions "
                "DISABLED. SpendTrail can never place orders or move funds, and will "
                "reject a key that has write access.",
    },
    "salt_edge": {
        "title": "Bank account via Salt Edge (UK / EU / global)",
        "accesses": [
            "Transaction history and account balances for the bank accounts you select",
        ],
        "stores": [
            "An encrypted Salt Edge customer and connection reference (read-only)",
            "Transactions and balances pulled from your bank, converted to your base currency",
        ],
        "stores_secret": True,
        "read_only": True,
        "note": "You authorise access inside Salt Edge's interface, never on SpendTrail. "
                "SpendTrail requests account details and transactions only — it can never "
                "initiate payments or move funds.",
    },
    "india_aa": {
        "title": "Bank account via India Account Aggregator",
        "accesses": [
            "Transaction history and account summaries for the accounts you consent to share",
        ],
        "stores": [
            "An encrypted consent handle issued by the Account Aggregator (read-only)",
            "Transactions and balances pulled from your FIPs, converted to your base currency",
        ],
        "stores_secret": True,
        "read_only": True,
        "note": "You approve a time-bound consent on your Account Aggregator's consent "
                "manager (Finvu / Setu). SpendTrail receives read-only financial information "
                "for the scope you approve and can never initiate payments.",
    },
}


def disclosure_for(provider: str) -> dict:
    """Return the disclosure for a provider. Raises KeyError if unknown."""
    return DISCLOSURES[provider]


def all_disclosures() -> list[dict]:
    """All disclosures (provider key included), ordered by KNOWN_PROVIDERS."""
    out = []
    for p in KNOWN_PROVIDERS:
        d = DISCLOSURES.get(p)
        if d:
            out.append({"provider": p, **d})
    return out

"""Where a call that carries vault text may go (ADR-009, REQ-13, REQ-23)."""
from dataclasses import dataclass


class ConsentRequired(RuntimeError):
    """Vault text would reach a cloud model without consent, and no local-only alias is configured."""


@dataclass(frozen=True)
class CloudPolicy:
    consent: bool                     # VAULT_CLOUD_CONSENT
    local_alias: str | None = None    # a gateway alias whose providers all run locally (P0: smart_local)

    def alias_for(self, requested: str, carries_vault_text: bool) -> str:
        if self.consent or not carries_vault_text:
            return requested
        if self.local_alias is None:
            raise ConsentRequired("vault text cannot go to a cloud model: VAULT_CLOUD_CONSENT is false and "
                                  "no local-only alias is configured")
        return self.local_alias

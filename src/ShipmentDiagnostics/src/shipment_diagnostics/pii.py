"""Keep personal data away from the LLM.

Names, street lines, phone numbers and package descriptions are replaced with
tokens such as `<SHIP_TO_PHONE>` before anything is sent. City, state, postal
code and country stay visible because most carrier rejections are about them.
Carrier error messages often echo request values, so they are scrubbed too.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from shipment_diagnostics.models import ShipmentRequest

PERSONAL_ADDRESS_FIELDS = ("name", "street1", "street2", "phone")

_SIDES = {"shipFrom": ("SHIP_FROM", "sender"), "shipTo": ("SHIP_TO", "recipient")}
_FIELD_LABELS = {
    "name": "name",
    "street1": "street address",
    "street2": "second address line",
    "phone": "phone number",
}

# Values shorter than this are not searched for in free text: they match too much.
_MIN_SCRUB_LENGTH = 3

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 10 to 15 digits with optional separators: phone numbers, not US ZIP+4 (9 digits).
_PHONE = re.compile(r"(?<![\w])\+?\d(?:[\s().-]*\d){9,14}(?![\w])")
# Long bare digit runs: account numbers and similar identifiers.
_LONG_NUMBER = re.compile(r"(?<!\d)\d{8,}(?!\d)")

TOKEN_PATTERN = re.compile(r"<(?:SHIP_FROM|SHIP_TO|PACKAGE_\d+)_[A-Z0-9]+>|<EMAIL>|<PHONE_NUMBER>|<NUMBER>")


@dataclass
class RedactedShipment:
    """A shipment request with personal values replaced by tokens."""

    request: dict[str, Any]
    vault: dict[str, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    keep: set[str] = field(default_factory=set)

    def scrub(self, text: str) -> str:
        """Remove personal values and personal-looking patterns from free text."""
        for token, value in sorted(self.vault.items(), key=lambda item: -len(item[1])):
            if len(value) >= _MIN_SCRUB_LENGTH:
                text = re.sub(re.escape(value), token, text, flags=re.IGNORECASE)
        text = _EMAIL.sub("<EMAIL>", text)
        text = _PHONE.sub(lambda m: m.group(0) if m.group(0) in self.keep else "<PHONE_NUMBER>", text)
        text = _LONG_NUMBER.sub(lambda m: m.group(0) if m.group(0) in self.keep else "<NUMBER>", text)
        return text

    def find_leaks(self, text: str) -> list[str]:
        """Tokens whose original value still appears in `text`."""
        lowered = text.lower()
        return [
            token for token, value in self.vault.items() if len(value) >= _MIN_SCRUB_LENGTH and value.lower() in lowered
        ]

    def humanise(self, text: str) -> str:
        """Replace tokens in model-written text with readable labels."""
        return TOKEN_PATTERN.sub(lambda m: self.labels.get(m.group(0), "a personal detail"), text)


def redact(request: ShipmentRequest) -> RedactedShipment:
    data = request.model_dump(mode="json", by_alias=True)
    redacted = RedactedShipment(request=data)

    for side, (prefix, who) in _SIDES.items():
        address = data[side]
        # Postal codes are visible to the model, so they must survive scrubbing.
        redacted.keep.add(address["postalCode"])
        for name in PERSONAL_ADDRESS_FIELDS:
            token = f"<{prefix}_{name.upper()}>"
            # Labelled even when empty: the model may still name a missing field by its token.
            redacted.labels[token] = f"the {who}'s {_FIELD_LABELS[name]}"
            value = address.get(name)
            if value:
                redacted.vault[token] = value
                address[name] = token

    for index, package in enumerate(data["packages"], start=1):
        token = f"<PACKAGE_{index}_DESCRIPTION>"
        redacted.labels[token] = f"the description of package {index}"
        if package.get("description"):
            redacted.vault[token] = package["description"]
            package["description"] = token

    return redacted

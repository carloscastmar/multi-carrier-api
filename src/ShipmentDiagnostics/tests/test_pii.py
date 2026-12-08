import json

from shipment_diagnostics.pii import redact


def test_personal_fields_are_replaced_by_tokens(request_factory):
    redacted = redact(request_factory().request)

    assert redacted.request["shipTo"]["name"] == "<SHIP_TO_NAME>"
    assert redacted.request["shipTo"]["street1"] == "<SHIP_TO_STREET1>"
    assert redacted.request["shipTo"]["phone"] == "<SHIP_TO_PHONE>"
    assert redacted.request["shipFrom"]["name"] == "<SHIP_FROM_NAME>"
    assert redacted.request["packages"][0]["description"] == "<PACKAGE_1_DESCRIPTION>"
    assert redacted.vault["<SHIP_TO_NAME>"] == "Jane Doe"


def test_address_location_fields_stay_visible(request_factory):
    redacted = redact(request_factory().request)

    assert redacted.request["shipTo"]["city"] == "Atlanta"
    assert redacted.request["shipTo"]["state"] == "GA"
    assert redacted.request["shipTo"]["postalCode"] == "30301"
    assert redacted.request["shipTo"]["countryCode"] == "US"


def test_empty_personal_fields_get_no_token(request_factory):
    redacted = redact(request_factory({"shipTo.phone": None}).request)

    assert redacted.request["shipTo"]["phone"] is None
    assert "<SHIP_TO_PHONE>" not in redacted.vault


def test_redaction_does_not_change_the_original(request_factory):
    request = request_factory().request
    redact(request)

    assert request.ship_to.name == "Jane Doe"


def test_scrub_removes_known_values_case_insensitively(request_factory):
    redacted = redact(request_factory().request)

    text = redacted.scrub("Address for JANE DOE at 456 oak ave could not be validated")

    assert text == "Address for <SHIP_TO_NAME> at <SHIP_TO_STREET1> could not be validated"


def test_scrub_removes_emails_phones_and_long_numbers(request_factory):
    redacted = redact(request_factory().request)

    text = redacted.scrub("Contact ops@acme.example or +1 (555) 010-9999. Account 123456789 failed.")

    assert "ops@acme.example" not in text
    assert "010-9999" not in text
    assert "123456789" not in text
    assert "<EMAIL>" in text and "<PHONE_NUMBER>" in text and "<NUMBER>" in text


def test_scrub_keeps_the_request_postal_codes_and_zip_plus_four(request_factory):
    redacted = redact(request_factory({"shipTo.postalCode": "30301-1234"}).request)

    assert redacted.scrub("Postal code 30301-1234 is not valid") == "Postal code 30301-1234 is not valid"


def test_find_leaks_reports_values_still_present(request_factory):
    redacted = redact(request_factory().request)
    data = json.dumps(redacted.request)

    assert redacted.find_leaks(data) == []
    assert redacted.find_leaks(data + " Jane Doe") == ["<SHIP_TO_NAME>"]


def test_humanise_turns_tokens_into_labels(request_factory):
    redacted = redact(request_factory().request)

    text = redacted.humanise("Check <SHIP_TO_PHONE> and <SHIP_FROM_STREET1>; <EMAIL> was removed.")

    assert text == "Check the recipient's phone number and the sender's street address; a personal detail was removed."

# FedEx: how this API ships and why FedEx rejects shipments

> Curated notes, not the official documentation. The service levels, mapping and confirmed error
> codes come from this repository's FedEx adapter and its tests. Field limits marked
> "(verify)" come from the FedEx Ship API documentation and should be checked against it.

## Service levels

`serviceLevel` is matched without spaces, punctuation or case, with or without the `FedEx`
prefix. Accepted values and the FedEx service each one selects:

| serviceLevel examples | FedEx service |
| --- | --- |
| `First Overnight` | FIRST_OVERNIGHT |
| `Priority Overnight` | PRIORITY_OVERNIGHT |
| `Standard Overnight` | STANDARD_OVERNIGHT |
| `2 Day AM` | FEDEX_2_DAY_AM |
| `2 Day` | FEDEX_2_DAY |
| `Express Saver` | FEDEX_EXPRESS_SAVER |
| `Ground` | FEDEX_GROUND |
| `Ground Home Delivery` | GROUND_HOME_DELIVERY |

An empty `serviceLevel` means `Ground` (FEDEX_GROUND). Any other value is rejected by the API
itself with `invalid_service_level` before FedEx is called; suggest the closest value from the
table (for example `Overnight` -> `Priority Overnight`, `Two Day` -> `2 Day`).

## How request fields reach FedEx

| Request field | FedEx field |
| --- | --- |
| `shipFrom` | `requestedShipment.shipper` |
| `shipTo` | `requestedShipment.recipients[0]` |
| `name` | `contact.personName` |
| `phone` | `contact.phoneNumber` (left out when empty) |
| `street1`, `street2` | `address.streetLines[0]`, `[1]` |
| `city` | `address.city` |
| `state` | `address.stateOrProvinceCode` |
| `postalCode` | `address.postalCode` |
| `countryCode` | `address.countryCode` |
| `packages[n].weight` / `dimensions` | `requestedPackageLineItems[n]` |

So a FedEx error that mentions `recipients[0]` is about `shipTo`, and `shipper` is about
`shipFrom`.

## Confirmed error codes

| Code | Meaning | What to change |
| --- | --- | --- |
| `RECIPIENTS.CONTACT.PHONENUMBER.REQUIRED` | The recipient has no phone number. | `shipTo.phone` -> ask the user. |
| `INVALID.INPUT.EXCEPTION` | FedEx validation failed. The message lists each failing FedEx field in brackets, for example `NotNull...recipients[0].contact.phoneNumber`. | Map each listed FedEx field to the request field with the table above. |
| `GROUND.SHIPPING.NOTAUTHORIZED` | The FedEx account is not enabled for Ground. Common on sandbox accounts. | Use an Express service, `Priority Overnight` is the usual choice. |
| `invalid_service_level` | The API did not recognise `serviceLevel`. | Pick a value from the service level table. |
| `invalid_postal_code` | The postal code is not valid for the address (returned by the mock adapter for `00000`). | Ask the user for the correct postal code. |
| `NOT.AUTHORIZED.ERROR` | The API's FedEx credentials were rejected. | Not fixable by changing the request. |
| `SYSTEM.UNAVAILABLE.EXCEPTION`, `INTERNAL.SERVER.ERROR` | FedEx had a temporary problem. | Not fixable; retry later. |

## Address rules (verify)

- `phoneNumber` is required for the recipient and the shipper. FedEx expects 10 to 15 digits; for
  US and Canada, 10 digits without the country code.
- Each street line can hold at most 35 characters. A longer line needs to be split across
  `street1` and `street2`, which only the user can do.
- `personName` can hold at most 70 characters.
- For the US and Canada, `stateOrProvinceCode` must be the two-letter code (`GA`, not `Georgia`;
  `ON`, not `Ontario`). For the US, `postalCode` is 5 digits or ZIP+4 (`30301-1234`), and it must
  belong to that state.
- `countryCode` is the two-letter ISO code. The United Kingdom is `GB`, not `UK`. Puerto Rico is
  `PR`.

## Not fixable by changing the request

Account or credential problems, carrier outages, and package weight or size beyond what the
service allows. Weight and dimensions are facts about the parcel; never suggest changing them.

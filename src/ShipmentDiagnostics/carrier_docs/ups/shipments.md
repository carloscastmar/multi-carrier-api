# UPS: how this API ships and why UPS rejects shipments

> Curated notes, not the official documentation. The service levels, mapping and confirmed error
> codes come from this repository's UPS adapter and its tests. Field limits marked "(verify)"
> come from the UPS Shipping API documentation and should be checked against it. The UPS adapter
> has not yet been tested against the UPS test environment.

## Service levels

`serviceLevel` is matched without spaces, punctuation or case. Raw UPS service codes also work.

| serviceLevel examples | UPS service code |
| --- | --- |
| `Next Day Air` | 01 |
| `Second Day Air` | 02 |
| `Ground` | 03 |
| `3 Day Select` | 12 |
| `Next Day Air Saver` | 13 |
| `Next Day Air Early AM` | 14 |
| `Second Day Air AM` | 59 |

`2nd Day Air` is not recognised: use `Second Day Air`. An empty `serviceLevel` means `Ground`
(03). Any other value is rejected by the API itself with `invalid_service_level` before UPS is
called; suggest the closest value from the table.

## How request fields reach UPS

| Request field | UPS field |
| --- | --- |
| `shipFrom` | `Shipment.Shipper` and `Shipment.ShipFrom` |
| `shipTo` | `Shipment.ShipTo` |
| `name` | `Name` |
| `phone` | `Phone.Number` (left out when empty) |
| `street1`, `street2` | `Address.AddressLine[0]`, `[1]` |
| `city` | `Address.City` |
| `state` | `Address.StateProvinceCode` |
| `postalCode` | `Address.PostalCode` |
| `countryCode` | `Address.CountryCode` |
| `packages[n].description` | `Package[n].Description` |

An error about `Shipper` or `ShipFrom` is about `shipFrom`; `ShipTo` is about `shipTo`.

## Confirmed error codes

| Code | Meaning | What to change |
| --- | --- | --- |
| `invalid_service_level` | The API did not recognise `serviceLevel`. | Pick a value from the service level table. |
| `invalid_postal_code` | The postal code is not valid for the address (returned by the mock adapter for `00000`). | Ask the user for the correct postal code. |
| `120100` | Missing or invalid shipper number: the API's UPS account number. | Not fixable by changing the request. |
| `250002` | Invalid authentication information: the API's UPS credentials. | Not fixable by changing the request. |
| `190001`, `190002` | UPS is temporarily unavailable. | Not fixable; retry later. |

Other UPS errors arrive with a numeric code and a message naming the field, for example a
message about an invalid `ShipTo` postal code or state.

## Address rules (verify)

- `Name` and each `AddressLine` can hold at most 35 characters. Longer values need to be shortened
  or split by the user.
- The shipper phone number is required for many services and for international shipments. US
  numbers are 10 digits.
- For the US and Canada, `StateProvinceCode` must be the two-letter code, and the postal code must
  match the state.
- `CountryCode` is the two-letter ISO code (`GB` for the United Kingdom, not `UK`).
- International shipments need a package `Description`. This API cannot add one in a suggestion:
  tell the user to add it.

## Not fixable by changing the request

Account or credential problems, UPS outages, and package weight or size beyond what the service
allows. Weight and dimensions are facts about the parcel; never suggest changing them.

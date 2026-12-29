# Mediqo location provider

## Current behavior

Healthcare directory locality input supports manual entry and listed cities. Optional type-ahead is behind `VITE_GEOAPIFY_API_KEY`; without that setting it makes no external request and stays manual. The adapter limits results to India, returns locality/city/postcode labels, debounces typing, cancels superseded requests and falls back to manual entry on provider errors. No key is present in the current environment, so live coverage has not been verified. Patient home addresses and clinical data are not sent to this adapter.

Provider and facility directories have an opt-in list/map switch. The map embed loads only after the visitor selects Map and a provider with valid public coordinates. It uses the OpenStreetMap website's embed view with attribution. Directions open an OpenStreetMap route for the selected public destination; the Mediqo browser location is not inserted into that external link. OSM public map and route availability is best-effort and has no Mediqo SLA. Straight-line distance filtering is computed by the API across all eligible providers. Home Care assignment and eligibility continue to use their separate server rules; proximity does not establish eligibility.

## Provider evaluation

- **MapLibre GL JS** is an open-source interactive map renderer. It does not supply map tiles, geocoding, or directions, so each of those still needs a provider.
- **Geoapify** currently offers address autocomplete with city, locality, postcode, and coordinates. Its published Free plan lists 3,000 credits per day and up to five requests per second, permits commercial production use within quota, and requires Geoapify and data-source attribution. Basic geocoding requests cost one credit. India locality coverage for Yellareddyguda, Ameerpet, SR Nagar, Madhura Nagar, and spelling variants has not been tested.
- **MapTiler Cloud** offers geocoding autocomplete and map tiles. Its current pricing page labels the $0 plan for testing, personal, or non-commercial use and lists Flex at USD $30 per month, so it is not selected for the production path.
- **OpenStreetMap public Nominatim** is unsuitable for autocomplete: its policy forbids autocomplete and sets a maximum of one request per second. Do not use it for this feature.
- **OpenStreetMap standard tiles** are best-effort with no SLA; visible attribution, caching, and valid web referrer handling are required. They are not configured as a production tile service.
- **Photon public demo** is suitable for local evaluation only; its maintainers do not guarantee availability. A self-hosted Photon instance requires operating and updating its data index.

## Enablement requirements

Before enabling autocomplete, configure a Geoapify key whose allowed web origins are restricted to the Mediqo domains and local development origins. Monitor daily credits, preserve provider attribution, and validate the named Hyderabad localities with synthetic strings. A browser public key is visible by design; an unrestricted key must not be used.

Before enabling Geoapify, configure a key restricted to Mediqo web origins. Live map tiles and routes should be checked against current OSM usage requirements and expected traffic; use the list view if the public map service is unavailable. No patient identifiers, clinical information, or browser location are included in map or directions requests.

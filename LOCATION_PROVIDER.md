# Mediqo location provider

## Current behavior

Healthcare directory locality input supports manual entry and currently listed cities. Optional type-ahead is behind `VITE_GEOAPIFY_API_KEY`; without that setting it makes no external request and remains a manual field. The adapter sends only the directory location query, restricts results to India, debounces typing, cancels superseded requests, and falls back to manual entry on provider errors. Patient home addresses and clinical data are not passed to this adapter.

No map renderer or routing provider is configured. Organization coordinates already exist and may be used for local straight-line distance calculations. Home Care assignment and eligibility continue to use their existing server rules; proximity does not establish eligibility.

## Provider evaluation

- **MapLibre GL JS** is an open-source interactive map renderer. It does not supply map tiles, geocoding, or directions, so each of those still needs a provider.
- **Geoapify** currently offers address autocomplete with city, locality, postcode, and coordinates. Its published Free plan lists 3,000 credits per day and up to five requests per second, permits commercial production use within quota, and requires Geoapify and data-source attribution. Basic geocoding requests cost one credit. India locality coverage for Yellareddyguda, Ameerpet, SR Nagar, Madhura Nagar, and spelling variants has not been tested.
- **MapTiler Cloud** offers geocoding autocomplete and map tiles. Its current pricing page labels the $0 plan for testing, personal, or non-commercial use and lists Flex at USD $30 per month, so it is not selected for the production path.
- **OpenStreetMap public Nominatim** is unsuitable for autocomplete: its policy forbids autocomplete and sets a maximum of one request per second. Do not use it for this feature.
- **OpenStreetMap standard tiles** are best-effort with no SLA; visible attribution, caching, and valid web referrer handling are required. They are not configured as a production tile service.
- **Photon public demo** is suitable for local evaluation only; its maintainers do not guarantee availability. A self-hosted Photon instance requires operating and updating its data index.

## Enablement requirements

Before enabling autocomplete, configure a Geoapify key whose allowed web origins are restricted to the Mediqo domains and local development origins. Monitor daily credits, preserve provider attribution, and validate the named Hyderabad localities with synthetic strings. A browser public key is visible by design; an unrestricted key must not be used.

Before maps or directions are shown, select a tile and route provider, confirm its attribution/licensing and rate limits, and verify it does not receive patient identifiers or clinical information. A route distance must be labeled separately from straight-line distance. If provider service is absent or unavailable, typed addresses and the list view remain usable.

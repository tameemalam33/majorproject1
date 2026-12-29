export async function requestAddressSuggestions(query, apiKey, fetcher = fetch, signal) {
  const text = String(query ?? "").trim();
  if (text.length < 3 || !apiKey) return [];
  const params = new URLSearchParams({ text, filter: "countrycode:in", lang: "en", limit: "5", format: "geojson", apiKey });
  const response = await fetcher(`https://api.geoapify.com/v1/geocode/autocomplete?${params}`, {
    method: "GET", signal, credentials: "omit", cache: "no-store", referrerPolicy: "strict-origin-when-cross-origin",
  });
  if (!response.ok) throw new Error("Address suggestions are unavailable.");
  const body = await response.json();
  const features = Array.isArray(body?.features) ? body.features : [];
  return features.flatMap(feature => {
    const properties = feature?.properties;
    const coordinates = feature?.geometry?.coordinates;
    const label = typeof properties?.formatted === "string" ? properties.formatted.trim() : "";
    if (!label || !Array.isArray(coordinates) || !coordinates.every(Number.isFinite)) return [];
    return [{
      label, locality: String(properties.suburb ?? properties.neighbourhood ?? properties.quarter
        ?? properties.village ?? properties.town ?? properties.city ?? "").trim(),
      city: String(properties.city ?? properties.town ?? properties.village ?? "").trim(),
      state: String(properties.state ?? "").trim(), postalCode: String(properties.postcode ?? "").trim(),
      longitude: coordinates[0], latitude: coordinates[1],
    }];
  }).slice(0, 5);
}

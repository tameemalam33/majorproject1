export type AddressSuggestion = {
  label: string; locality: string; city: string; state: string; postalCode: string; longitude: number; latitude: number;
};
export function requestAddressSuggestions(
  query: string,
  apiKey: string,
  fetcher?: typeof fetch,
  signal?: AbortSignal,
): Promise<AddressSuggestion[]>;

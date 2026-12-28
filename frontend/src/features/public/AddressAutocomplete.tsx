import { useEffect, useId, useState } from "react";
import { requestAddressSuggestions, type AddressSuggestion } from "./locationProvider.mjs";

const apiKey = import.meta.env.VITE_GEOAPIFY_API_KEY ?? "";

export function AddressAutocomplete({ name, value = "", className = "ds-control", label = "City or locality", options = [] }: {
  name: string; value?: string; className?: string; label?: string; options?: string[];
}) {
  const id = useId();
  const [text, setText] = useState(value);
  const [suggestions, setSuggestions] = useState<AddressSuggestion[]>([]);
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    setText(value);
  }, [value]);
  useEffect(() => {
    if (text.trim().length < 3 || !apiKey) { setSuggestions([]); setUnavailable(false); return; }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void requestAddressSuggestions(text, apiKey, fetch, controller.signal).then(rows => {
        if (!controller.signal.aborted) { setSuggestions(rows); setUnavailable(false); }
      }).catch(() => {
        if (!controller.signal.aborted) { setSuggestions([]); setUnavailable(true); }
      });
    }, 300);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [text]);
  return <>
    <input id={id} className={className} name={name} value={text} onChange={event => setText(event.target.value)}
      list={id + "-suggestions"} placeholder="City, locality or PIN code" autoComplete="off" aria-label={label} />
    <datalist id={id + "-suggestions"}>{options.map(option => <option key={option} value={option} />)}
      {suggestions.map(item => <option key={item.label} value={item.label} />)}</datalist>
    {unavailable && <small role="status">Address suggestions are unavailable. You can enter a location manually.</small>}
    {!apiKey && <small>Enter a location manually. Optional address suggestions are not configured.</small>}
  </>;
}

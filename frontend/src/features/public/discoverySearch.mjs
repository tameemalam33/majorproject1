const localityAliases = new Map([
  ["ameerpet", "ameerpet"], ["ammeerpet", "ameerpet"], ["ameer pet", "ameerpet"],
  ["yellareddy guda", "yellareddyguda"], ["yellareddy gudda", "yellareddyguda"],
  ["s r nagar", "srnagar"], ["s r nager", "srnagar"], ["sr nagar", "srnagar"],
  ["madhura nagar", "madhuranagar"], ["madhura nager", "madhuranagar"],
]);

function words(value) {
  const clean = String(value ?? "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("en-IN").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  if (!clean) return [];
  const compact = clean.replaceAll(" ", "");
  const canonical = localityAliases.get(clean) ?? localityAliases.get(compact);
  return canonical ? [canonical] : clean.split(/\s+/);
}

function distance(left, right, cutoff) {
  if (Math.abs(left.length - right.length) > cutoff) return cutoff + 1;
  let previous = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let i = 1; i <= left.length; i += 1) {
    const current = [i];
    let rowMinimum = i;
    for (let j = 1; j <= right.length; j += 1) {
      current[j] = Math.min(current[j - 1] + 1, previous[j] + 1, previous[j - 1] + (left[i - 1] === right[j - 1] ? 0 : 1));
      rowMinimum = Math.min(rowMinimum, current[j]);
    }
    if (rowMinimum > cutoff) return cutoff + 1;
    previous = current;
  }
  return previous[right.length];
}

export function discoveryScore(value, query) {
  const termWords = words(query);
  if (!termWords.length) return 1;
  const rawWords = words(value);
  const candidateWords = [...rawWords];
  for (let start = 0; start < rawWords.length; start += 1) {
    for (let width = 2; width <= 3 && start + width <= rawWords.length; width += 1) {
      candidateWords.push(rawWords.slice(start, start + width).join(""));
    }
  }
  const joined = candidateWords.join(" ");
  const term = termWords.join(" ");
  if (joined.includes(term)) return 100 - Math.max(0, joined.length - term.length) / 100;
  let score = 0;
  for (const token of termWords) {
    const best = candidateWords.reduce((current, candidate) => {
      if (candidate.startsWith(token)) return Math.max(current, 70 - Math.max(0, candidate.length - token.length));
      const cutoff = token.length >= 9 ? 2 : token.length >= 5 ? 1 : 0;
      const edits = distance(token, candidate, cutoff);
      return edits <= cutoff ? Math.max(current, 50 - edits * 10) : current;
    }, 0);
    if (!best) return 0;
    score += best;
  }
  return score / termWords.length;
}

export function discoveryMatches(value, query) {
  return discoveryScore(value, query) > 0;
}

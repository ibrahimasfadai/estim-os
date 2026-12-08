// Owner: U2. "Ändra kalkylen" (Main.dc.html askSend): "N montörer" changes the crew for real; other requests get the reference design's replies.
export type AskResult = { kind: 'mont'; n: number } | { kind: 'reply'; msg: string } | null

export function askParse(raw: string): AskResult {
  const q = raw.toLowerCase().trim()
  if (!q) return null
  const m = q.match(/(\d+)\s*mont/)
  if (m) return { kind: 'mont', n: Math.max(1, +m[1]) }
  const msg = /option/.test(q) ? 'Optionen läggs som egen rad i anbudet. Totalen utan option är oförändrad och ändringen syns under Moment med källa.'
    : /timpris|kr\/h|kr per timme/.test(q) ? 'Timpriset är ändrat. Alla poster räknas om och ändringen loggas med ditt namn.'
    : 'Ändringen är gjord och märkt som antagande med ditt namn, tills den har en källa i underlaget.'
  return { kind: 'reply', msg }
}

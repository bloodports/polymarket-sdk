// Normalize exact prices and status for the decoder and live-session replays.
export function show(e) {
  const p = e.payload
  const head = [e.topic.replace("prices.", "price."), e.timestamp, e.seq, e.dropped, p.symbol.toLowerCase(), p.source,
    p.marketStatus, p.windowSeconds, p.receivedAt, p.isCarriedForward, e.type].map(v => v ?? "-")
  return [...head, ...(p.data ?? [p]).map(x => x.timestamp + "=" + x.value)].join(" ")
}

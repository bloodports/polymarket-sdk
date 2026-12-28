# Discovery verification

This review covers the 22 discovery actions in [the pinned client inventory](methods.csv). It checks the public surface in Blood, the unified TypeScript client, Python's public async client and the underlying models where appropriate. It uses synthetic HTTP responses. The read-only [example](../examples/discover/main.blood) is a separate smoke check of live market discovery and one book.

See [saving and resuming pages](checkpoints.md) for worker handoffs, cursor formats and replay limits.

## Walk the catalog

Use `TagQuery`, `TeamQuery`, `SeriesQuery` or `ClarificationQuery` with `.fetch()?` for one slice. For multiple calls, create `.pages()?` once. The starting offset, repeated filters and page size stay bound to the returned `CatalogPages<T>`. A failed request or decode leaves the cursor on that page.

```blood
pub fn first_tags() -> polymarket.Collected<polymarket.Tag> needs { polymarket.Http } fails { polymarket.Error } {
    let q = polymarket.TagQuery {
        locale: .Some("en"), page: polymarket.Offset { limit: 25 },
    }
    q.pages()?.collect(.Some(30))?
}
```

`.next()?` yields a `Slice<T>` and advances. A short slice ends the traversal. An exactly full last slice can require an empty follow-up request. `.collect(.Some(n))?` checks for extra rows on a copy. Inspect `.end` to distinguish a complete set from the prefix of a longer one. The server applies a maximum page size of 50 for series and 100 for these other listings. Offsets can shift when listings change.

## Keep the original Gamma response

Use `MarketQuery.fetch()` for binary markets. The unified client skips rows with any other outcome count. A keyset page can therefore have zero usable items and still carry a continuation. Read `next` before stopping, or use the standard paginator.

Use `MarketQuery.fetch_raw()` when auditing the feed, collecting unnormalized data, or checking a field that the SDK does not yet know. The same filters, HTTP errors and cursor checks apply. The SDK retains the original JSON only on this path. Projection uses the saved object and makes no additional request.

```blood
pub fn first_pair() -> Option<polymarket.Market> needs { polymarket.Http } fails { polymarket.Error } {
    let q = polymarket.MarketQuery {}
    let page = q.fetch_raw()?
    for row in page.items {
        if row.market()? is .Some(m) { return .Some(m) }
    }
    .None
}
```

| Need | Entry point | Result |
| --- | --- | --- |
| All rows on one page | `MarketQuery.fetch_raw()`, `EventQuery.fetch_raw()` | A `Page<GammaMarket>` or `Page<GammaEvent>` with the original continuation. For another request, assign `page.next` to `q.common.page.cursor` only when present. |
| One object | `MarketDetail.fetch_raw()`, `EventDetail.fetch_raw()` | An ID or slug lookup with the same locale and include flags as the normalized read. |
| Offline replay | `parse_gamma_markets(body)`, `parse_gamma_events(body)` | Parse keyset responses. For one object, use `GammaMarket.parse(body)` or `GammaEvent.parse(body)`. |
| Unknown fields | `row.field_json(key)` | `.None` if missing, `.Some("null")` for JSON null. Strings include their JSON quotes. Numbers preserve precision. For many keys, parse `row.json()` once with `std.json.Doc.parse`. |
| Nested rows | `GammaEvent.markets()` | All original market rows, including pending and categorical markets. Missing or null lists return `.None`. |
| Binary projection | `GammaMarket.market()`, `GammaEvent.event()` | Apply the standard validation to the saved object. A non-binary market projects to `.None`. A malformed binary market produces a schema error. |

A raw market validates the ID, condition ID, labels, prices, token IDs and position IDs. The arrays can have different lengths. Check each index independently. A raw event checks the ID and defers nested validation. The original object is a snapshot. Mutating a decoded field never changes `json()` or the later projection. Do not infer trading permissions from the presence of a raw field, a token or a price.

### Supplemental models

- Set `EventQuery.include_chat` or `EventDetail.include_chat` to `.Some(true)` to request chats. Inspect `event.extra.chats`. A supplied empty array differs from an absent or null response. Templates, collections, categories and tag labels use the same convention.
- Check `market.extra.lifecycle` for `rfq_enabled` and deployment flags. Read exact CLOB volume windows, legacy fees and bounds from `market.extra.economics`. The current fee schedule remains on `market.trading.fee_schedule`. Gamma timestamps retain the source text, including mixed formats in `market.extra.timeline.uma_end_date`.
- Related markets are not necessarily binary. Read `market.extra.related`, then use `labels()` and `prices()` to validate the two independently encoded arrays. The original strings are also available. Treat category elements as untrusted JSON.
- The [raw field fixture](../fixtures/gamma_attributes.json) compares 190 additional populated fields against the TypeScript Gamma schemas. The [selection fixture](../fixtures/gamma_raw.json) checks five unfiltered snapshots and the two binary rows returned by the unified model. The optional [Arrow models](frames.md) target the normalized paginator results and omit these supplementary fields.

## Respect server depth limits

- `Search.pages(text)?` keeps results grouped by page. `Search.limit` applies to each category in each request. `pages.collect(.Some(3))?` returns up to three `Results` objects. Each has separate event, profile and tag lists. An empty category, or even an entirely empty page with `has_more`, does not end the search.
- `user_comment_pages(user, q, order, ascending)?` counts replies and top-level comments toward the page size. `CommentQuery.pages(parent)?` counts only top-level comments for offset pagination. Both expose the same `CommentPages` traversal and collect individual comments.
- `CommentQuery.holders_only` and `positions` accept `.Some(true)`, `.Some(false)` or `.None` for omission. When an offset query is required, the Python cursor distinguishes an explicit false from an omitted filter. When both flags are off and the sort is eligible, the keyset endpoint omits both. Code using the earlier boolean fields can wrap its values in `.Some(...)`.
- Search stops after page 100 and offset comments stop when the next offset would exceed 200. If a final accessible page still reports `has_more`, the SDK returns that page with `limit_reached` and no usable continuation. The next call yields `.None`. A collection reports `.DepthLimit`. A narrower search can help. The comments-by-address endpoint has no date range filter to go deeper. This follows the TypeScript cap for search even when the pinned Python client would request another page.

Read [collection semantics](market-data.md#collect-a-bounded-sample) before choosing an item cap. Collecting an exact boundary can trigger one more request.

### Compare page traversal

The [14 walk cases](../fixtures/discovery_walks.json) exercise the TypeScript public client iterator, the Python async paginator's native dataframe drain and the imported Blood library. Each replay checks the request target and count, number of items, final identifier or category sizes, and stop condition. Cases 10 and 11 reach offset 200 with a full page of comments. Case 14 returns `hasMore` on search page 100. TypeScript and Blood stop there. [Python's result](../fixtures/discovery_walks-py.txt) includes page 101. The [Gamma specification](https://docs.polymarket.com/api-reference/search/search-markets-events-and-profiles) declares an integer page, so the SDK uses the TypeScript traversal limit.

## Trace a result

Each number is a one-based row in its fixture. **G** is [gamma.json](../fixtures/gamma.json) under `cases`, **C** is [community.json](../fixtures/community.json). The other columns point into [gamma_queries.json](../fixtures/gamma_queries.json) and [gamma_failures.json](../fixtures/gamma_failures.json). The response cases include HTTP and schema rejections. An empty query column means the primary case covers the full input.

| TypeScript action | Model | Queries | Responses | Behavior reviewed |
| --- | --- | --- | --- | --- |
| `listMarkets` | G 1 | 1, 3–7 | 1–2, 72–79, 88–92 | Both protocol versions, repeated arrays, exact liquidity and volume, numeric order aliases, opaque keyset continuation, categorical rows and identifier limits. |
| `fetchMarket` | G 2 | 10–14 | 3–4, 39–71 | Opaque ID, slug, nested event URL, locale and tag expansion. Reject non-binary details. Unknown protocol versions disable book selection. |
| `fetchMarketTags` | G 3 | 15 | 5–6 | Preserve the complete market key, including leading zeros. Escape the resource path and parse tag references. |
| `listEvents` | G 4 | 2, 8–9 | 7–8, 80–87 | Default open state, unrestricted state, all sort, date, game, tag and embedding options. Carry the original filters into the next page. |
| `fetchEvent` | G 5 | 16–20 | 9–10, 93–105 | ID, slug, URL, locale, lines, chat and template flags. Preserve raw metadata and skip categorical children. |
| `fetchEventTags` | G 6 | 21 | 11–12 | Fetch event tag references with the full opaque ID. Preserve optional translation state. |
| `listTags` | G 7 | 22 | 13–14 | Templates, carousel, locale, sorting and offset continuation. Nested template values and active event counts. |
| `fetchTag` | G 8 | 23–24 | 15–16 | Template selection by ID and localized slug lookup. Reject the unsupported slug and template combination. |
| `fetchRelatedTags` | G 9 | 25–26 | 17–18 | ID lookups support empty filtering and status. Slug lookups return unfiltered relations and reject incompatible parameters. |
| `fetchRelatedTagResources` | G 10 | 27–28 | 19–20 | Status, locale and omit-empty selection work for both ID and slug forms. Decode each tag and template. |
| `listSeries` | G 11 | 29–30 | 21–22 | Repeating slugs, locale, closed state, recurrence, ordering, event exclusion, page size cap 50 and offset resumption. |
| `fetchSeries` | G 12 | 31 | 23–24 | Preserve the key and locale. Check tags, collections, nested events, series metadata and translation flag. |
| `listTeams` | G 13 | 32 | 25–26 | Preserve repeated provider filters, names, leagues and abbreviations. Order and advance using the original page size. |
| `listSports` | G 14 | — | 27–28 | Single request without a query. Preserve sport names, timestamps, tags, resolution, ordering and the opaque series key. |
| `fetchSportsMarketTypes` | G 15 | — | 29–30 | Unwrap marketTypes to an ordered array of strings and preserve unfamiliar values. |
| `fetchPublicProfile` | G 16 | — | 31–32, 37–38 | Typed address and all public profile fields. A 404 returns None, a 403 retains the HTTP error and a successful null body is a schema failure. |
| `listMarketClarifications` | G 17 | 33–34 | 33–34 | Repeated market, event and question filters, transaction hash, order and resumption. Status and visibility are TypeScript-only. |
| `search` | G 18 | 35–38 | 35–36 | Page numbers start at one. Exercise every filter and resume. Stop after page 100 while exposing has_more and limit_reached. |
| `listComments` | C 1–2 | 39–42, 46–49 | 106–107, 114–118 | Keyset ordering and both offset triggers. Count root messages only. Resume prior offsets, retain filters and report the offset cap. |
| `listCommentsByUserAddress` | C 3 | 43 | 110–111, 127 | A user page counts replies too. Compare creation order, ascending flag, offset string and second page. |
| `fetchCommentsById` | C 4 | 44 | 108–109, 119–126 | Preserve opaque keys, thread replies, nested profiles, position sizes, reaction labels and media. Both settings of get_positions. |
| `listComboMarkets` | C 6 | 45 | 112–113, 128–139 | Use the RFQ origin. Join multiple exclusions, escape continuation tokens, enforce binary lengths and require pending. A null cursor ends the walk. |

## Reproduce the review

1. Run `scripts/fields discovery/listMarkets` to see the mapping. Replace the operation name to inspect another row.
2. Run `scripts/evidence` to check the request field inventory, a successful fixture for each method and separate HTTP and schema failures. A cursor only earns coverage on a resumed call. Shared timeout, cancellation and retry controls have [separate fixtures](../fixtures/read_policy.json).
3. Run `scripts/ci --upstreams ../ts-sdk ../py-sdk` with [the pinned checkouts](../CONTRIBUTING.md). The model comparison visits populated leaves in every mapped discovery response. Native tests exercise the public API without a network or account. `scripts/evidence --require-current` checks the resulting local report.

The review counts 173 request fields and 2,054 result leaves once per action. The recorded field comparisons also count the second pagination shape for comments and the fields found only in Python. See [the documented differences](parity.md#discovery-failure-policy) before porting code that depends on malformed inputs, ambiguous filter combinations or unknown enum values. The test corpus cannot guarantee equivalence for all possible inputs, future service changes or a live deployment.

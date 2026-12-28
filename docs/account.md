# Portfolio and account verification

Run [the offline comparisons](../CONTRIBUTING.md) to reproduce these results. Row numbers start at one. Use the [field map](field-map.json) and `scripts/fields account/listComboPositions` to trace the parameters and model fields, including nested leg details.

## Builder trades and combo portfolios

These three operations are public reads. The [populated response fixtures](../fixtures/portfolio-models.json) extend the [community examples](../fixtures/community.json). The comparison checks 107 result fields in all three clients. The [query fixtures](../fixtures/portfolio_queries.json) run through the client factories and assert the emitted requests. All three groups include HTTP 422, malformed envelopes and invalid rows.

| Operation | Community example | Query rows | Checks |
| --- | ---: | ---: | --- |
| `listBuilderTrades` | 5 | 1–7 | Builder code, order and market filters, `assetId` and `tokenId`, starting cursor, continuation, end marker, invalid builder code |
| `listComboActivity` | 7 | 8–16 | Wallet, deduplication including an outcome suffix, multiple conditions, service limits, continuation |
| `listComboPositions` | 8 | 17–30 | Same filters plus statuses, ordering, watermark boundaries and invalid ranges |

Use `BuilderTrades.pages()`, `ComboUser.position_pages(filter)` or `ComboUser.activity_pages()` to retain the initial filters across requests. Keep separate cursors for each user and filter combination. A failed page leaves the pending cursor intact. A repeated cursor produces a pagination error. Python wraps Data v2 cursors with filter metadata, so the comparisons resume each client with its own returned cursor and check the server request.

- The watermark filters use epoch seconds and include both endpoints. Blood follows Python's last supported second of 9999 in query 26. The two optional response clocks ending in `_us` preserve the server's microseconds.
- Builder match times accept seconds, milliseconds, microseconds and calendar timestamps. Creation and update dates use milliseconds for numeric inputs. Calendar strings retain up to nine fractional digits within the signed nanosecond range.
- Blood keeps a single asset ID and refuses conflicting aliases. `ComboActivity.action()` and `ComboStatus.parse()` leave unfamiliar wire values available for logging or a later decoder.

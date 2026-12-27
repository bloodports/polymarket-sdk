# Working in this repository

Use this file for code changes. For an integration, start with [README.md](README.md) and [docs/methods.csv](docs/methods.csv).

## Find the operation

- Search by either upstream method spelling in `docs/methods.csv`. The Blood symbol and test name identify the implementation and its contract. The status definitions and pinned references are in [docs/parity.md](docs/parity.md).
- Read the actual signature with `blood --frozen --json map sdk native --kind fn --all`. In an editor, search for `pub fn` and the symbol. Check `needs` for providers and `fails` for recoverable errors.
- Follow the current unified TypeScript action and tests. Compare Python behavior and use the official API specification to resolve differences. Keep dated, pinned references when recording a discrepancy.

## Make the change

- Put models, validation, serialization and protocols in `sdk/`. Keep network adapters in `native/`. Code in `examples/discover/` consumes the published surface. SDK runtime code is Blood.
- Preserve unknown enum strings when the protocol admits new values. Refuse ambiguous amounts and identifiers. Keep asset IDs opaque, distinguish seconds from milliseconds and retain precision in decimal strings.
- Supply network, clock, randomness, signing and wallet operations through typed services. Avoid ambient credentials and global mutable clients. Keep retries bounded and limited to operations whose outcome is known to be safe to repeat.
- Use only synthetic identities for private test cases. Never log credentials, signatures or authenticated payloads. Never submit live orders, create keys, initiate transactions, move funds, or use a funded wallet. Read [SECURITY.md](SECURITY.md).
- Add an ordinary test for the public entry point and a failing case. Use a seed parameter for properties. Wire new comparisons into the existing fixture runner when possible.

## Verify locally

```bash
blood --version
blood --frozen check
blood --frozen test
scripts/ci
```

See [CONTRIBUTING.md](CONTRIBUTING.md) to populate the package cache and prepare the optional pinned upstream comparisons. A passing inventory checks names and evidence links. Full parity requires the strict gate and executed differential tests.

Keep local commits small. Batch pushes. Never change repository visibility, transfer ownership, publish packages or create releases without explicit approval.

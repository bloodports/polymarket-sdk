# Security policy

This project is pre-alpha. Blood's TLS and cryptography implementations are unaudited. No version of this SDK has been reviewed for custody, live trading or production use.

## Reporting a vulnerability

Use [GitHub private vulnerability reporting](https://github.com/bloodports/polymarket-sdk/security/advisories/new) if available. Otherwise, contact the repository owner privately through an existing trusted channel. If neither route is available, request a private contact without disclosing details.

Include the affected commit, Blood version, platform, impact and a minimal offline reproduction with fabricated inputs. Never attach credentials, signed orders, wallet backups, traffic captures or logs containing authentication headers. Give maintainers time to reproduce the issue and coordinate a fix before disclosure.

## Trust boundaries

- **Signing** stays with the host. A signer must check the intended chain, exchange, signer, funder, amounts, side, builder, expiry and wallet type. Check the wire fields as well as the typed message. Some order options are outside the EIP-712 signature.
- **Secrets** belong in a host-managed secret store. `std.Redacted` prevents accidental display. It provides no guarantee of memory erasure. Treat signatures, serialized commands, authenticated WebSocket frames and session material as sensitive.
- **Transport** must verify TLS, reject unexpected redirects, cap frame and body sizes, and avoid logging request bodies or headers. The [TLS provider](docs/clients.md#choose-a-tls-provider) belongs to the host. Examples use `tls.Unaudited` for direct public reads. Keep production credentials away from all examples and proxy adapters. Use independently reviewed transports and signers for security-sensitive work.
- **Approvals** can authorize maximum ERC-20 spending and ERC-1155 access to all holdings. Limit wallet authority separately from CLOB authorization. Choose `AllowanceRecovery.Never` unless an explicit host policy permits those grants.
- **Ambiguous writes** require reconciliation. A timeout can follow successful acceptance. Do not retry an order, cancellation, heartbeat, transfer or wallet operation solely because the response was lost.
- **Market data** can be stale or malicious. Invalidate local depth on disconnects, sequence gaps and schema errors. Require a fresh snapshot before treating the book as usable.

## Development and CI

Use deterministic mock services for all authenticated tests. Public smoke tests are opt-in and read-only. Never submit live orders, make wallet transactions, send funds, create real credentials or connect a funded wallet in development or CI.

If sensitive material is exposed, revoke it at its source, end the affected sessions, rotate dependent credentials and notify the owner privately. Removing a file or rewriting history alone cannot invalidate a leaked secret.

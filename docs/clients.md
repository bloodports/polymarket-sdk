# Clients, providers and credential lifetimes

Start with `polymarket.Client.production()?` or pass an `Environment` to `Client.new`. The client is a value. A transport, clock, task pool and signer enter through `provide` where needed. A client on its own cannot make an authenticated request.

## Choose a TLS provider

Blood 0.0.29 uses an explicit TLS effect. The core `polymarket` package has no TLS dependency. Native HTTP and WebSocket applications declare `Dep { name: "tls", source: .Blood, caps: [.Fs] }` in their package. When upgrading, remove the old `["http", "tls"]` grant, add `source: .Blood` to the remaining HTTP grants and regenerate the lock with `blood pkg update`. The [consumer manifest](../README.md#add-the-package) shows the whole dependency list.

Provide a single `tls.Tls` layer around the entire connection lifetime, including worker tasks and cleanup. Pass it through helpers with `needs { tls.Tls }`. The [HTTP example](../examples/discover/main.blood) and [shared reader](../examples/discover/pool.blood) use Blood's pure implementation, `tls.Unaudited`, for public data. It requires the host trust roots and is experimental. Do not send secrets or use live funds. No native TLS backend is selected inside the SDK.

For plaintext loopback tests use `tls.Disabled`. Secure sockets then fail the handshake without sending an upgrade request. This provider never grants permission to use a cleartext URL. Unit tests using only the HTTP stub or a mock connection need no TLS provider.

### Opt in to AWS-LC in a consumer

If your application permits native code, add this dependency alongside `tls` in the [consumer manifest](../README.md#add-the-package).

```blood
Dep { name: "tls.awslc", source: .Blood, allow_ffi: true, caps: [.Fs, .Random] }
```

Replace `tls.Unaudited` in your entry point's `provide` list with `tls.awslc.Sys, tls.awslc.Live`. Run `blood pkg lock` and `blood pkg fetch`. Blood's [AWS-LC adapter](https://github.com/anomalyco/blood/tree/e81cbcb1b714fe58b5f7105029795fb684385674/pkg/tls/awslc) uses pinned static archives and a C shim. Enabling FFI trusts native code with the privileges of the process. AWS-LC uses its own system randomness. A mock Blood random source cannot make a handshake deterministic.

Use `scripts/check-consumer --aws-lc --print-manifest` to inspect the manifest without fetching anything. `scripts/check-consumer --aws-lc` installs and tests that choice in a temporary project. Only a host that opts in needs these archives. The SDK packages and default checks do not enable FFI.

Blood 0.0.29 [parses peer certificates in its AWS-LC adapter](https://github.com/anomalyco/blood/blob/e81cbcb1b714fe58b5f7105029795fb684385674/pkg/tls/awslc/live.blood#L542-L585). An intercepting proxy that worked with 0.0.28 may now return `CertError.BadEncoding`. Check the proxy and certificate chain. The [public stream examples](streams.md#try-system-tls-in-the-example) can explicitly use a verified system channel for testing. The SDK never switches providers on a handshake failure.

## Measure HTTP requests

Provide a `polymarket_native.HttpObserver` and place `polymarket_native.ObservedHttp(env)` above an `http.Client`. The [consumer test](../examples/discover/observation_tests.blood) counts only Gamma responses. No logger runs unless you install this layer. Use `RateUpdates` separately for account quota updates.

Each `HttpSample` contains an optional endpoint group, method, phase, outcome and elapsed nanoseconds. The observer never receives a URI, address, path, body, raw error or header. If you have custom hosts, supply the environment the layer actually sees. Use the canonical environment above `Routed` and the target environment below it. An unrelated host is `.None`. When several endpoint groups share a base URL, do not use that label to infer the operation.

- `.Head` measures opening a response. Status includes 4xx and 5xx. Read and close operations stay with the underlying provider. An error reading the body after the head is outside this timing.
- `.Batch` includes the zero-based request index and batch size. The transport buffers these responses together. Every item has the same batch elapsed time, including failed items.
- A request can fail before there is a status. Separate `.Dns`, `.Connect`, `.Tls(kind)`, `.Redirect` and `.BodyRead` in metrics. `.Timeout(phase)` carries the phase and `.Cancelled` records cancellation. `.RequestFailed` covers invalid input and unclassified transport errors. These outcomes contain no host-provided error text. The SDK does not alter the retry policy in response to an observation.
- A clock that moves backwards yields `.None` for elapsed time. The observer cannot return a failure. It may run concurrently, so keep it bounded and avoid blocking a reader on output.

## Interpret a retry delay

Read layers treat an integer `Retry-After` as seconds. For a date, `polymarket.retry_after_seconds(header, now)` accepts all three HTTP date forms, rounds a future deadline up to whole seconds and returns zero for past dates. A malformed date yields `.None`. Values beyond the unsigned integer range saturate to the maximum delay. The [58 header cases](../fixtures/retry_after.json) cover the public midpoint endpoint on both official clients, including all twelve months and the two-digit year cutoff to within one millisecond. Python also accepts `+2`, `1.5` and `1e2` as numbers. Blood follows TypeScript's integer grammar, consistent with [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3).

For a rate-limited read the default pause is one second when no delay was supplied. The read layer returns the error if the requested delay exceeds five seconds. The opt-in `retry_transient_status` policy respects this same upper bound for 408, 500, 502, 503 and 504. The default policy returns those statuses immediately. Check the [per-attempt policy](parity.md#http-controls) and observe the caller's cancellation token. Never turn a read retry setting into permission to repeat a signed command.

## Configure an environment

```blood
let env = polymarket.Environment.production()?
env.name = "internal"
env.gamma = "https://discovery.example.org"
env.set_header(.Rest(.Gamma), "X-Trace", std.Redacted.new("local"))?
let routes = polymarket_native.Routing.trusted(env)?
let client = polymarket.Client.new(env)
```

Only fork from trusted configuration. The preproduction fork retains production contracts, RPC, perpetuals and sockets. **It can still reach live services.** An endpoint receives the requests and credentials for its service. Clear inherited defaults with `env.clear_headers(scope)` before changing trust boundaries.

- For public or authenticated REST, put `polymarket_native.Routed(routes)` immediately after a single-hop `http.Client` provider, before `Public`, `SignedReads` or the other SDK request layers. Build the routes after all endpoint edits. Do not mix environments inside one routed scope.
- `DataTransport(env)` and `BuilderDataTransport(env)` accept the environment directly for public retry policies. The simple request layers assume production unless `Routed` is installed.
- External signer and RPC endpoints are supplied separately. Keep them distinct from SDK service origins. Limit the routed scope to SDK traffic, disable redirects and never send custom credentials through untrusted middleware.
- `Client.subscribe` snapshots the endpoint and defaults. Use `Feeds` or `ControlledFeeds` to connect. For the single-market API use `ConfiguredMarkets(env)`. For RFQ and private perpetual sessions use `PrivateSessions(SessionNetwork.trusted(env))`.

| Header scope | Recipients |
| --- | --- |
| `.Rest(.Gamma)`, `.Rest(.Clob)`, `.Rest(.Data)`, `.Rest(.Predictions)` | Their individual REST endpoints |
| `.ClobMarket`, `.ClobUser` | Separate CLOB WebSocket handshakes |
| `.Rest(.Perps)` | Perpetual REST and both perpetual WebSocket interfaces |
| `.Rest(.Combos)` | RFQ REST and the quoter WebSocket |
| `.ComboBuilder`, `.CollateralReturn`, `.Relayer` | Separate gateways |
| `.Sports`, `.Realtime` | Sports and Polybolt handshakes respectively |

Names are compared without ASCII case distinctions. An explicit request header takes precedence. The SDK rejects control bytes and reserved framing, signature and handshake fields. Header values are redacted. A buffer in the underlying HTTP stack can still contain the original bytes. Never log a complete request.

## Select the narrowest account flow

| Need | Entry point | Effect on the account |
| --- | --- | --- |
| Public reads | `Client.production` | None |
| Existing host-verified identity | `Client.with_account` | Local snapshot only |
| Select the default or an explicit wallet | `Client.resolve_wallet` | The default performs a read for an existing UUPS deployment |
| Reuse or obtain CLOB credentials | `Client.authenticate` | Validates the active key. May ask the wallet to attest and request a new key |
| Also ensure wallet readiness | `Client.authenticate_ready` | **May request a beacon wallet deployment** through `RelayCommands` |
| Discard an access snapshot | `Client.public_only` | Local projection only |
| End authenticated access | `Client.end_authentication` | **Deletes the active API key** and invalidates the store |
| Cancel managed feeds and end access | `ClientSession.end_authentication` | Signals registered subscriptions and revokes the key |

For the high-level workflow resolve the identity first. Install the matching account provider, then call `authenticate_ready` only with deployment authority. The additional `ReadyWallet` reports `Direct`, `Existing` or `Deployed` with its receipt. A failure during setup invalidates the local credentials. No workflow grants token allowances by default. The Python compatibility query `is_gasless_ready` also returns true for a ready EOA. Use `uses_relayer` for the actual route. `Client.supports_gasless` and `has_builder_api_key` reflect the scoped gateway provider.

The optional `BloodHmac` store is experimental. Keep private keys outside the process. A production integration needs independent security review of the host signer, HMAC, HTTP and WebSocket stacks. A nonzero nonce and provided credentials are mutually exclusive. Zero is the default when no nonce is specified. Only a missing or unauthorized key permits fallback. A 400 response to creation permits one derivation using the same signed proof.

## Own every live handle

For independent readers on shared sockets use [a stream pool](streams.md#share-connections-between-readers). One pool owns one client configuration. Stop the runner and close the pool before changing identities.

`Client.open_session()` creates a linear owner. Register distinct groups with `session.subscribe(...)`, then run each group in a task scope. Closing one handle leaves other groups intact. `session.close_subscriptions()` signals all groups and permits new subscriptions. Wait for the enclosing scope to join the workers. Consume every handle with `.close()`. Finally consume the owner with `.close()` for local cleanup or `.end_authentication()?` for revocation. Independently created RFQ and perpetual sessions have separate close operations.

Revoke only after signing tasks have stopped. The high-level method checks the active identity and key against the supplied snapshot. It rejects a stale snapshot before deleting anything. After a deletion attempt the store is invalidated even if the server responds with an error. Previously cloned values and external caches cannot be erased by the SDK. Drop them explicitly. A server rejection means revocation is unconfirmed.

## Compose extensions

Use `client.extend({ ctx => ... })` for immediate, typed composition with a borrowed callback. Successive results are accessible through `actions.previous` and `actions.added`. For a factory that must run again at each access transition, pass a named function of type `fn(move Client) -> A` to `client.decorated`. The [offline example](../examples/discover/extensions.blood) checks both directions using a stubbed client and compares all environment fields against the pinned TypeScript SDK.

```bash
blood --frozen run discover.extensions.main
blood --frozen run discover.client_auth.main
blood --frozen run discover.wallet_ready.main
```

These three programs use synthetic identities and in-process network substitutes. The last program checks simulated deployment behavior. No live credential, order or transaction is needed.

## Experimental predictions service

Polymarket marks this TypeScript getter as specific to its own UI and warns external consumers against adopting it. It may break even in a patch release. Use the named [discovery](discovery.md) and [market data](market-data.md) APIs for public markets. This compatibility surface has no documented stable resource paths.

`client.predictions()` takes an isolated snapshot of the configured predictions endpoint and its headers. It copies no CLOB credentials. The [wire contract](../sdk/prediction_wire.blood) separates `PredictionReads` from `PredictionWrites`. Wire `polymarket_native.PredictionReader` with `http.Client` and `std.sys.Clock` for one HTTPS hop. Supply `RateUpdates` and `ReadDelay` for `get`. Commands require `PredictionWriter` and `RateUpdates`, and have no retry option. Never send live commands from CI.

| TypeScript | [Blood](../sdk/predictions.blood) |
| --- | --- |
| `get` | `get(path, params, options, retries)` defaults to two bounded read retries. A raw HTTP status bypasses status retries. |
| `post`, `patch` | `post(path, json, options)` and `patch(path, json, options)` take optional, pre-encoded JSON. Preserve the difference between `.None` and `.Some("null")`. |
| `del` | `delete(path, json, params, options)` accepts both a JSON payload and query pairs. |
| `json` with optional schema | `.Json` validates syntax and keeps the original text. Use `data.decode` with a typed result callback to validate the payload. |
| `text`, `arrayBuffer`, `blob`, `empty` | `.Text`, `.Bytes`, `.Blob` with its media type, and `.Empty`. |
| `raw` | `.Raw` returns the status, ordered header bytes, body, retry hint and quota. The native implementation buffers up to 16 MiB. Treat all these fields as sensitive. |

Query pairs use the form encoding of `URLSearchParams`, including repeated keys. Paths are relative to the endpoint and reject traversal, fragments and raw whitespace. Use `PredictionOptions` to set the 30,000 ms per-attempt timeout or disable it with `.None`. Cancel the containing task scope to stop a request. Per-call headers override defaults by case-insensitive name. Framing and signature headers remain reserved. The SDK supplies its own Blood package metadata. For rejected requests, use the status, machine code and retry hint. The normal error omits free-form response text and raw bodies.

Run `blood --frozen run discover.predictions.main` for the [offline HTTP replay](../examples/discover/predictions.blood). The [matching TypeScript comparison](../scripts/predictions.mjs) exercises only synthetic responses.

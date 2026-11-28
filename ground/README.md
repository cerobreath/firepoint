# firepoint-ground

Ground station for the Fire Point challenge. It takes evidence from the edge thermal nodes (Raspberry Pi) and from
Copernicus screening runs (`firepoint-eo screen`), fuses everything into a single inspection queue and shows it to the
operator on a Sentinel-2 map. Reviews, live updates and the audit trail are included.

```
Pi (firepoint-edge) ──evidence:batch──▶ Caddy ─▶ API (FastAPI, N replicas) ──▶ Postgres/PostGIS
firepoint-eo screen ──screens:import──▶            │  crops, runs ──▶ S3 (SeaweedFS / any S3)
                                                    └─ outbox ──▶ NATS JetStream ──▶ fusion worker
                                       browser ◀── SSE ◀────────────┘
```

## Run

```bash
cd firepoint/ground
cp .env.example .env            # then replace every change-me
docker compose up -d --build
open http://localhost:8080      # dashboard; Grafana http://localhost:3000
```

`bootstrap` runs once per deploy: it applies migrations (under an advisory lock), creates the bucket and the JetStream
stream. `api` and `worker` start only after it succeeds.

## Frontend development

Owners: Denys (frontend, `web/`), Andrii (backend, everything else under `ground/`).

```bash
cd firepoint/ground
make dev     # .env with random local secrets + full stack + Vite with HMR in a container
make seed    # synthetic screen run (8 incidents around Kyiv, S1/S2/S3, 4 sites) through screens:import
open http://localhost:5173   # edit web/src, the browser updates live; /api and SSE are proxied to Caddy
```

| Target | What it does |
|---|---|
| `make dev` | `compose.yaml` + `compose.dev.yaml`: one API replica, `web` service runs `vite --host` on :5173 |
| `make web` | Vite on the host instead of the container, proxied to `http://localhost:8080` |
| `make seed` | idempotent; re-running imports nothing new (deterministic evidence IDs) |
| `make logs` / `make ps` | api, worker and web logs / service status |
| `make down` / `make reset` | stop / stop and drop all volumes (database, S3, node_modules) |
| `make verify` | typecheck, lint, unit + architecture tests of `web/` |

Reviewing candidates in the UI needs the operator token: `grep FP_OPERATOR_TOKENS .env` (part after `operator:`).
The seed data is synthetic, for layout and interaction work only; real runs come from `firepoint-eo screen`.

## Wire up data

```bash
# EO screening run (operator token from FP_OPERATOR_TOKENS)
.venv/bin/firepoint-ground import-screen ../../data/firepoint/screen/example-site --api http://localhost:8080 --token <op>

# edge node: issue a per-device token (shown once)
docker compose run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig"
# on the Pi: /etc/firepoint-edge/edge.toml  server = "http://<laptop-lan-ip>:8080"
#            /etc/firepoint-edge/secrets.env FIREPOINT_EDGE_TOKEN=<token>
```

## Guarantees

| Property | How |
|---|---|
| Idempotent ingest | Deterministic UUIDv5 `evidence_id`, `ON CONFLICT DO NOTHING`. Retries from the edge outbox are harmless |
| Poison items don't block the edge | Invalid items go to `ingest_rejects` and are still returned in `accepted` |
| No lost events | Transactional outbox in the same TX, relayed with `FOR UPDATE SKIP LOCKED` + `Nats-Msg-Id` dedup |
| Operator decisions survive re-fusion | `identity.assign` maps fresh clusters onto persisted `candidate_key`s; reviewed candidates win merges |
| Rejected but new evidence arrives | Reopened to `pending_review`, system entry in the audit |
| Concurrent reviews | Optimistic concurrency (`expected_revision`, HTTP 409) |
| Audit | `review_actions` is append-only (trigger refuses UPDATE/DELETE) |
| Blobs | Content-addressed sha256 keys, immutable; presigned GET with TTL for the browser |
| Auth | Per-device argon2id tokens (revocable one by one, verify cached 5 min); operators sign in with Microsoft Entra ID (server-side sessions, see below); static operator tokens compared in constant time |
| Horizontal scale | API is stateless (2 replicas in compose); worker replicas serialise on `pg_advisory_xact_lock` |

## Operator sign-in (Microsoft Entra ID)

The API is a backend-for-frontend: it runs the OpenID Connect Authorization Code flow with PKCE as a confidential
client, keeps the session in Postgres and gives the browser only an opaque HttpOnly cookie. Entra tokens never reach
the browser and are not stored: the ID token is validated once at sign-in and dropped.

```
browser ── GET /api/v1/auth/login?return_to=/x ──▶ API: state, nonce, PKCE verifier → auth_pending (10 min, single use)
        ◀── 302 Entra /authorize  + __Host-fp_login cookie (binds the flow to this browser)
browser ── Entra sign-in ──▶ GET /api/v1/auth/callback?code&state
        API: consume auth_pending, compare state, redeem code with the client secret, validate ID token, map app roles
        ◀── 302 /x  + __Host-fp_session cookie        (failure: 302 /sign-in?error=access_denied|not_assigned|state_mismatch|server_error)
```

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/auth/config` | `{"entra": bool}`, public |
| `GET /api/v1/auth/login?return_to=/path` | starts the flow; `return_to` must be a same-origin relative path, anything else becomes `/` |
| `GET /api/v1/auth/callback` | Entra redirect URI |
| `POST /api/v1/auth/logout` | deletes the session, returns `{"logout_url": ...}` (Entra end-session URL) for the browser to navigate to |
| `GET /api/v1/whoami` | `{"name", "email", "roles", "via": "entra"\|"token", ...}`, 401 when not signed in |

### Register the app in Entra

1. Entra admin center → App registrations → New registration. Supported account types: this organisational directory
   only (single tenant). Redirect URI, platform **Web**: `https://<host>/api/v1/auth/callback`.
2. Authentication → add a second Web redirect URI `https://<host>/sign-in` (the post-logout redirect has to be a
   registered redirect URI). Leave implicit grant (access and ID tokens) unchecked.
3. Certificates & secrets → New client secret. Copy the secret **Value** straight into the deployment's secret store as
   `FP_ENTRA_CLIENT_SECRET`; never commit it or paste it into chat or tickets. Note the expiry and rotate before it.
4. App roles → create two roles, allowed member types **Users/Groups**: value `Operator` (review candidates) and value
   `Viewer` (read-only). The values must match `FP_ENTRA_WRITER_ROLE` / `FP_ENTRA_READER_ROLE`.
5. Enterprise applications → the same app → Properties → **Assignment required = Yes**. Users and groups → assign each
   operator the `Operator` or `Viewer` role. A user without a role is refused (`not_assigned`); with assignment
   required, Entra refuses them before the callback (`access_denied`).
6. Token configuration → Add optional claim → ID → `email`, so `whoami` can show it. Without it `email` is `null`.
7. API permissions: the delegated Microsoft Graph `openid`, `profile`, `email`, `offline_access` are enough. Grant admin
   consent if the tenant blocks user consent.
8. Overview → copy **Directory (tenant) ID** and **Application (client) ID**.

### Configuration

| Variable | Meaning |
|---|---|
| `FP_ENTRA_TENANT_ID` | Directory (tenant) GUID. Entra sign-in is off while this or the client ID is empty |
| `FP_ENTRA_CLIENT_ID` | Application (client) ID; the required ID token `aud` |
| `FP_ENTRA_CLIENT_SECRET` | client secret value, from the secret store |
| `FP_ENTRA_REDIRECT_URI` | exactly the registered redirect URI, `https://<host>/api/v1/auth/callback` |
| `FP_PUBLIC_ORIGIN` | `https://<host>`, the origin the browser uses; checked against `Origin` on cookie-authenticated writes |
| `FP_ENTRA_API_SCOPE` | optional extra scope (e.g. `api://<app-id>/<scope>`) appended to `openid profile email offline_access` |
| `FP_ENTRA_WRITER_ROLE` / `FP_ENTRA_READER_ROLE` | app role values mapped to review rights / read-only (default `Operator` / `Viewer`) |
| `FP_SESSION_TTL_S` / `FP_SESSION_IDLE_TTL_S` | absolute and idle session lifetime (default 8 h / 1 h) |
| `FP_DEV_INSECURE_COOKIES` | `true` only for plain `http://localhost` development: cookies lose `Secure` and the `__Host-` prefix |
| `FP_ENTRA_AUTHORITY` | defaults to `https://login.microsoftonline.com`; change only for a sovereign cloud |
| `FP_OPERATOR_TOKENS` | static operator tokens for scripts and demos; leave empty to disable them |

Start-up refuses a half-configured Entra setup: non-GUID tenant, missing secret, a non-https origin, or a redirect URI
on another origin than `FP_PUBLIC_ORIGIN` (the login cookie would never reach the callback). One deployment serves one
origin: for local work either use `https://localhost:8443` (Caddy, no dev flag) or Vite with
`FP_PUBLIC_ORIGIN=http://localhost:5173`, `FP_ENTRA_REDIRECT_URI=http://localhost:5173/api/v1/auth/callback` and
`FP_DEV_INSECURE_COOKIES=true`, registering that redirect URI in Entra as well.

### Security model

- Identity is the Entra object ID (`oid`) of the configured tenant, never the e-mail or UPN, which can be reassigned.
  The `operators` table is keyed by it and follows name and e-mail changes at every sign-in.
- ID token checks: RS256 only, key from the tenant's discovery JWKS, `iss` = the tenant issuer, `aud` = client ID
  (single audience), `exp`/`nbf`/`iat` with 60 s leeway, `nonce` from the pending login, `tid` = configured tenant.
- JWKS and discovery: 2 s timeouts, 64 KiB response cap, one retry, refresh ahead of expiry in the background, last good
  copy kept through an Entra outage (JWKS up to 24 h), an unknown `kid` refetches at most every 30 s.
- State and PKCE: 256-bit `state`, `nonce` and flow cookie, S256 challenge; the pending row is deleted on first use,
  expires after 10 minutes and must match the browser's `__Host-fp_login` cookie (login CSRF).
- Sessions: 256-bit random ID, only its sha256 is stored; `__Host-fp_session` is HttpOnly, Secure, SameSite=Lax,
  Path=/. A new ID is issued at every sign-in and the previous session is deleted. Absolute and idle expiry are checked
  in SQL on every request, so a logout or expiry applies on every replica at once. Expired rows are purged every 10 min.
- App roles are read at sign-in. A role change or account block in Entra takes effect at the next sign-in (at most
  `FP_SESSION_TTL_S`); to cut someone off at once, `UPDATE operators SET disabled_at = now() WHERE oid = '<oid>'`.
- CSRF: writes authenticated by the cookie need `X-Requested-With: fetch` and an `Origin` equal to `FP_PUBLIC_ORIGIN`
  (or, without `Origin`, `Sec-Fetch-Site: same-origin`). Bearer-token requests are unaffected.
- Audit: sign-in success and failure and sign-out are logged as JSON (`logger=firepoint_ground.audit`, `event=auth.*`)
  with the operator display name and the last four characters of the `oid`, for security investigation. Tokens, codes,
  e-mail addresses and Entra error text never go to logs or URLs; only the Entra error code and `AADSTS` number do.
  Metrics: `fp_auth_sign_ins_total{outcome,reason}`, `fp_auth_sign_outs_total`, `fp_auth_csrf_rejected_total{reason}`.
- Entra refresh tokens are discarded: the API calls no downstream API on the user's behalf.

## Limits and roadmap

- Fusion re-runs over the whole window (`FP_FUSION_WINDOW_DAYS`) because `fuse()` normalises scores per run.
  This is fine up to ~50k evidence items. Beyond that: H3 partitioning and an absolute score.
- Edge → ground over plain HTTP on the field LAN. Next: mTLS (per-node certs).
- MinIO stopped publishing images, so the stack uses SeaweedFS. Any S3 endpoint works (AWS S3, CDSE, Ceph RGW).
- k8s/Helm, retention policies and multi-tenancy are not built yet.
- Confidence values are heuristic, not calibrated (see firepoint-eo README).

## Tests

```bash
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -e .. -e ".[dev]"
.venv/bin/pytest -q && .venv/bin/ruff check src tests
```

`tests/test_session_store_pg.py` runs the migrations and the session SQL against a real database when
`FP_TEST_DATABASE_URL` points at a disposable PostGIS instance; it is skipped otherwise. Entra itself is faked: tokens
are signed with a throwaway RSA key and discovery, JWKS and the token endpoint are served by `httpx.MockTransport`.

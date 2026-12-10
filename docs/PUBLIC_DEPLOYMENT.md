# Public API deployment

The public target is an authenticated API behind HTTPS. The Streamlit demonstration UI is not an authenticated public website and must remain private. API consumers supply `Authorization: Bearer <key>`; do not place the key in browser JavaScript, URLs, or proxy access logs.

## Required environment

Use a dedicated service account with a private environment file at `/etc/nusalens/api.env` (owner only, mode 0600). Set `API_PUBLIC_MODE=true` and supply a unique random `API_KEY` of at least 32 characters through the host's secret storage. Public startup refuses an absent or short key. Also configure non-default database credentials, read-only database credentials, model endpoint, and the populated corpus. Keep PostgreSQL and Ollama bound to loopback or a private network.

The provided service unit binds the API to `127.0.0.1:8000` and uses one worker. Its concurrency guard allows one expensive request at a time; excess requests receive 503 with Retry-After. The existing per-IP rate limiter permits 30 requests per minute. These controls are process-local: adding workers or replicas requires a shared limiter and an explicit load test.

Install Caddy separately and configure `NUSALENS_DOMAIN` to the real DNS name. `deploy/Caddyfile` obtains and renews HTTPS certificates through Caddy's normal certificate management and proxies to the local API. Open only ports 80/443 externally. The Caddy configuration and service unit are templates; neither has been installed or validated on a staging host in this workspace.

## Release evidence required on the actual host

1. Validate the proxy configuration with the installed Caddy version and check the service account can read model/data files and only the intended writable directories.
2. Verify DNS, trusted TLS certificate, HTTP-to-HTTPS redirect, external health with a valid token, 401 without a token, and failure with an invalid token.
3. Run authenticated DOC, SQL, and HYBRID requests against the populated staging instance. Verify a partial response, out-of-scope abstention, overload 503, and oversized-body 413.
4. Run a representative concurrency/soak test on the target hardware. Record throughput, p50/p95 latency, memory, failure rate, and recovery after database/model interruption. Establish the expected traffic and latency budget before accepting the result.
5. Exercise encrypted database backup and restore, rollback to the previous application/configuration, key rotation, dependency updates, and application monitoring. Access and query logs can contain submitted questions; choose retention and access controls for the public service.

There is currently no staging host or domain. Public deployment checks, external load behavior, certificate issuance, backup restore, and monitoring are therefore unverified. Local model-quality scores cannot clear these public release requirements.

Proxy directive reference: [Caddy request body limits](https://caddyserver.com/docs/caddyfile/directives/request_body) and [automatic HTTPS requirements](https://caddyserver.com/docs/automatic-https). The checked-in template still requires validation with the binary installed on the target host.

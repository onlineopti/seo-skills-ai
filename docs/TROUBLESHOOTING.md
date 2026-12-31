# Troubleshooting Guide: SEO Skills AI

Common environment scenarios and solutions.

---

## 1. Portability & Permission Issues

### Windows Console Character Encoding
- **Symptom:** `UnicodeEncodeError: 'charmap' codec can't encode character...`
- **Solution:** SEO Skills AI scripts automatically call `sys.stdout.reconfigure(encoding='utf-8')` and use clean ASCII badges `[PASS]`, `[FAIL]`, `[OK]`. Ensure Python 3.10+ is active.

---

## 2. SSRF Security Blocks

### Localhost / Cloud Metadata Warning
- **Symptom:** `Security Alert: Target host resolves to private/prohibited IP...`
- **Cause:** `scripts/url_safety.py` blocks loopback, private networks, link-local, and cloud metadata, and re-checks redirect targets. Playwright navigation uses the same policy.
- **Solution:** Audit public `http`/`https` URLs only. Optional allowlist: `SEOSKILLS_ALLOWED_HOSTS`. Generated files stay under `SEOSKILLS_OUT_DIR` (default: the working directory).

---

## 3. Playwright Rendering Nuances

### Single Page Applications (Next.js / Astro / Vue)
- If pages require client-side hydration, use `scripts/capture_screenshot.py` or run `npx playwright install chromium` to enable headless rendering.

---

## 4. Streamable HTTP MCP Server (`scripts/mcp_server.py --http`)

Check that the server is up with `curl http://127.0.0.1:8765/healthz`. Set `SEOSKILLS_MCP_LOG=1` to print each request and its status to stderr. The JSON body of every response below names the check that failed.

### `403` Host header must be loopback
- **Cause:** The request reached the server with another `Host`, such as the public name of a reverse proxy. This check stops DNS rebinding.
- **Solution:** Let the proxy send a loopback `Host` upstream, such as `Host: 127.0.0.1:8765`, and keep the server on `127.0.0.1`. `--allow-non-loopback` turns this check off as well, so do not use it to get rid of the message.

### `403` Origin header is not allowed
- **Cause:** A browser page on another origin sent the request. Loopback origins and requests without `Origin` pass.
- **Solution:** List the exact origins, separated by commas and without a path, then restart the server: `SEOSKILLS_MCP_ALLOWED_ORIGINS=https://app.example.com`. There is no wildcard.
- **Still blocked in the browser?** The server sends no CORS headers and answers a preflight `OPTIONS` request with `501`. Serve the page and `/mcp` from one origin through a proxy.

### `405` on `GET /mcp`
- **Cause:** `/mcp` accepts `POST` for JSON-RPC and `DELETE` to close a session. The server does not offer an SSE stream on `GET`, so a `405` during a client's connection attempt can be normal.
- **Solution:** Send JSON-RPC with `POST /mcp`. Use `GET /healthz` for health checks.

### `404` Unknown or expired Mcp-Session-Id
- **Cause:** Sessions are kept in memory. They end with a restart or a `DELETE /mcp`, and the oldest one is dropped after 1,000 sessions.
- **Solution:** Send a new `initialize` request without the old header and use the `Mcp-Session-Id` of its response. A `404` that says `Not Found` means the path is wrong. The default is `/mcp`, and `--path` changes it.

### `413` Request body exceeds 1048576 bytes
- **Cause:** The body is larger than 1 MiB. The limit is fixed.
- **Solution:** Send less in one call. For large JSON-LD, validate one graph at a time with `seo_schema`.

### Remote access
Keep the server on loopback and put a reverse proxy or tunnel with TLS **and authentication** in front of it. The server has no login of its own, so an open proxy gives everyone access to its tools. See [SECURITY.md](../SECURITY.md).

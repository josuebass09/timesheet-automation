/**
 * FreshBooks sign-in relay for the freshbooks-timesheet plugin (Cloudflare Worker).
 *
 * FreshBooks only issues tokens to apps that present a client secret, and a
 * plugin installed from a public repo cannot keep one. This Worker holds the
 * secret and does nothing else:
 *
 *   GET  /login     → redirects the browser to FreshBooks' sign-in page
 *   GET  /callback  → hands the authorization code to the plugin listening on 127.0.0.1
 *   POST /token     → exchanges a code (with its PKCE verifier) or a refresh token
 *   POST /revoke    → revokes a token
 *
 * It stores nothing and logs no request bodies. Tokens pass through it on their
 * way to the user's machine, where the plugin keeps them in the OS keychain.
 *
 * Config: FB_CLIENT_ID (wrangler.toml var), FB_CLIENT_SECRET (wrangler secret),
 * optional REDIRECT_URI (defaults to <this origin>/callback).
 */

export const AUTHORIZE_URL = "https://auth.freshbooks.com/oauth/authorize/";
export const TOKEN_URL = "https://api.freshbooks.com/auth/oauth/token";
export const REVOKE_URL = "https://api.freshbooks.com/auth/oauth/revoke";

// state = "<loopback port>.<random nonce>"; the plugin checks the nonce, we only need the port.
const STATE_RE = /^(\d{4,5})\.[A-Za-z0-9_-]{16,128}$/;
const CHALLENGE_RE = /^[A-Za-z0-9_-]{43,128}$/;
const MAX_BODY = 8192;

const SECURITY_HEADERS = {
  "Cache-Control": "no-store",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
};

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...SECURITY_HEADERS, "Content-Type": "application/json" },
  });
}

function text(status, body) {
  return new Response(body, { status, headers: { ...SECURITY_HEADERS, "Content-Type": "text/plain; charset=utf-8" } });
}

function redirect(location) {
  return new Response(null, { status: 302, headers: { ...SECURITY_HEADERS, Location: location } });
}

function loopbackPort(state) {
  const match = STATE_RE.exec(state || "");
  if (!match) return null;
  const port = Number(match[1]);
  return port >= 1024 && port <= 65535 ? port : null;
}

function redirectUri(request, env) {
  return env.REDIRECT_URI || new URL("/callback", request.url).toString();
}

function login(request, env) {
  const params = new URL(request.url).searchParams;
  const state = params.get("state");
  const challenge = params.get("code_challenge");
  if (!loopbackPort(state)) return text(400, "Invalid state.");
  if (!CHALLENGE_RE.test(challenge || "")) return text(400, "Invalid code_challenge.");
  const target = new URL(AUTHORIZE_URL);
  target.search = new URLSearchParams({
    response_type: "code",
    client_id: env.FB_CLIENT_ID,
    redirect_uri: redirectUri(request, env),
    state,
    code_challenge: challenge,
    code_challenge_method: "S256",
  }).toString();
  return redirect(target.toString());
}

function callback(request) {
  const params = new URL(request.url).searchParams;
  const state = params.get("state");
  const port = loopbackPort(state);
  if (!port) return text(400, "Invalid state. Start the sign-in again from Claude Code.");
  const forward = new URLSearchParams({ state });
  for (const key of ["code", "error", "error_description"]) {
    const value = params.get(key);
    if (value) forward.set(key, value.slice(0, 2048));
  }
  if (!forward.has("code") && !forward.has("error")) forward.set("error", "missing_code");
  return redirect(`http://127.0.0.1:${port}/callback?${forward}`);
}

async function readJson(request) {
  const raw = await request.text();
  if (raw.length > MAX_BODY) return null;
  try {
    const body = JSON.parse(raw);
    return body && typeof body === "object" && !Array.isArray(body) ? body : null;
  } catch {
    return null;
  }
}

async function forwardTo(url, payload) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await resp.text();
  return new Response(body || "{}", {
    status: resp.status,
    headers: { ...SECURITY_HEADERS, "Content-Type": "application/json" },
  });
}

function str(value) {
  return typeof value === "string" && value.length > 0 && value.length <= 4096 ? value : null;
}

async function token(request, env) {
  const body = await readJson(request);
  if (!body) return json(400, { error: "invalid_request", error_description: "JSON body required" });
  const common = { client_id: env.FB_CLIENT_ID, client_secret: env.FB_CLIENT_SECRET, redirect_uri: redirectUri(request, env) };
  if (body.grant_type === "authorization_code") {
    const code = str(body.code);
    const verifier = str(body.code_verifier);
    if (!code || !verifier) return json(400, { error: "invalid_request", error_description: "code and code_verifier required" });
    return forwardTo(TOKEN_URL, { ...common, grant_type: "authorization_code", code, code_verifier: verifier });
  }
  if (body.grant_type === "refresh_token") {
    const refresh = str(body.refresh_token);
    if (!refresh) return json(400, { error: "invalid_request", error_description: "refresh_token required" });
    return forwardTo(TOKEN_URL, { ...common, grant_type: "refresh_token", refresh_token: refresh });
  }
  return json(400, { error: "unsupported_grant_type" });
}

async function revoke(request, env) {
  const body = await readJson(request);
  const tok = body && str(body.token);
  if (!tok) return json(400, { error: "invalid_request", error_description: "token required" });
  return forwardTo(REVOKE_URL, { client_id: env.FB_CLIENT_ID, client_secret: env.FB_CLIENT_SECRET, token: tok });
}

export default {
  async fetch(request, env) {
    if (!env.FB_CLIENT_ID || !env.FB_CLIENT_SECRET) return text(500, "Relay is not configured.");
    const { pathname } = new URL(request.url);
    const route = `${request.method} ${pathname}`;
    switch (route) {
      case "GET /":
        return text(200, "freshbooks-timesheet sign-in relay");
      case "GET /login":
        return login(request, env);
      case "GET /callback":
        return callback(request);
      case "POST /token":
        return token(request, env);
      case "POST /revoke":
        return revoke(request, env);
      default:
        return text(404, "Not found.");
    }
  },
};

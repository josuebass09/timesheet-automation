import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import worker, { AUTHORIZE_URL, REVOKE_URL, TOKEN_URL } from "../src/index.js";

const ENV = { FB_CLIENT_ID: "public-id", FB_CLIENT_SECRET: "s3cret" };
const ORIGIN = "https://relay.example.workers.dev";
const STATE = "53682.abcdefghijklmnopqrstuvwx";
const CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM";

function get(path, env = ENV) {
  return worker.fetch(new Request(ORIGIN + path), env);
}

function post(path, body, env = ENV) {
  const raw = typeof body === "string" ? body : JSON.stringify(body);
  return worker.fetch(new Request(ORIGIN + path, { method: "POST", body: raw }), env);
}

describe("relay", () => {
  let calls;
  const realFetch = globalThis.fetch;

  beforeEach(() => {
    calls = [];
    globalThis.fetch = async (url, init) => {
      calls.push({ url, body: JSON.parse(init.body) });
      return new Response(JSON.stringify({ access_token: "a", refresh_token: "r", expires_in: 43200 }), { status: 200 });
    };
  });

  afterEach(() => {
    globalThis.fetch = realFetch;
  });

  it("refuses to run without the app credentials", async () => {
    const res = await get("/", { FB_CLIENT_ID: "public-id" });
    assert.equal(res.status, 500);
  });

  it("sends /login to FreshBooks with our client id, redirect URI and PKCE challenge", async () => {
    const res = await get(`/login?state=${STATE}&code_challenge=${CHALLENGE}`);
    assert.equal(res.status, 302);
    const target = new URL(res.headers.get("Location"));
    assert.equal(target.origin + target.pathname, AUTHORIZE_URL);
    assert.equal(target.searchParams.get("client_id"), "public-id");
    assert.equal(target.searchParams.get("redirect_uri"), `${ORIGIN}/callback`);
    assert.equal(target.searchParams.get("state"), STATE);
    assert.equal(target.searchParams.get("code_challenge"), CHALLENGE);
    assert.equal(target.searchParams.get("code_challenge_method"), "S256");
    assert.ok(!res.headers.get("Location").includes("s3cret"));
  });

  it("uses REDIRECT_URI when set", async () => {
    const res = await get(`/login?state=${STATE}&code_challenge=${CHALLENGE}`,
      { ...ENV, REDIRECT_URI: "https://auth.example.com/callback" });
    assert.equal(new URL(res.headers.get("Location")).searchParams.get("redirect_uri"), "https://auth.example.com/callback");
  });

  it("rejects /login with a bad state or challenge", async () => {
    for (const query of [`state=80.abcdefghijklmnopqrstuvwx&code_challenge=${CHALLENGE}`,
                         `state=nope&code_challenge=${CHALLENGE}`,
                         `state=${STATE}&code_challenge=short`,
                         `state=99999.abcdefghijklmnopqrstuvwx&code_challenge=${CHALLENGE}`]) {
      assert.equal((await get(`/login?${query}`)).status, 400, query);
    }
  });

  it("hands the code to the plugin on 127.0.0.1", async () => {
    const res = await get(`/callback?code=the-code&state=${STATE}`);
    assert.equal(res.status, 302);
    const target = new URL(res.headers.get("Location"));
    assert.equal(target.origin, "http://127.0.0.1:53682");
    assert.equal(target.pathname, "/callback");
    assert.equal(target.searchParams.get("code"), "the-code");
    assert.equal(target.searchParams.get("state"), STATE);
    assert.equal(res.headers.get("Referrer-Policy"), "no-referrer");
  });

  it("forwards a denied sign-in as an error", async () => {
    const res = await get(`/callback?error=access_denied&state=${STATE}`);
    const target = new URL(res.headers.get("Location"));
    assert.equal(target.searchParams.get("error"), "access_denied");
    assert.equal(target.searchParams.get("code"), null);
  });

  it("never redirects a callback with a bad state", async () => {
    const res = await get("/callback?code=x&state=evil.com");
    assert.equal(res.status, 400);
    assert.equal(res.headers.get("Location"), null);
  });

  it("adds the secret when exchanging a code", async () => {
    const res = await post("/token", { grant_type: "authorization_code", code: "c", code_verifier: "v", client_secret: "x" });
    assert.equal(res.status, 200);
    assert.deepEqual(await res.json(), { access_token: "a", refresh_token: "r", expires_in: 43200 });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, TOKEN_URL);
    assert.deepEqual(calls[0].body, {
      client_id: "public-id", client_secret: "s3cret", redirect_uri: `${ORIGIN}/callback`,
      grant_type: "authorization_code", code: "c", code_verifier: "v",
    });
  });

  it("requires the PKCE verifier", async () => {
    const res = await post("/token", { grant_type: "authorization_code", code: "c" });
    assert.equal(res.status, 400);
    assert.equal(calls.length, 0);
  });

  it("refreshes tokens", async () => {
    await post("/token", { grant_type: "refresh_token", refresh_token: "old" });
    assert.equal(calls[0].body.grant_type, "refresh_token");
    assert.equal(calls[0].body.refresh_token, "old");
    assert.equal(calls[0].body.client_secret, "s3cret");
  });

  it("passes FreshBooks errors through", async () => {
    globalThis.fetch = async () => new Response(JSON.stringify({ error: "invalid_grant" }), { status: 401 });
    const res = await post("/token", { grant_type: "refresh_token", refresh_token: "old" });
    assert.equal(res.status, 401);
    assert.deepEqual(await res.json(), { error: "invalid_grant" });
  });

  it("rejects other grants and malformed bodies", async () => {
    assert.equal((await post("/token", { grant_type: "client_credentials" })).status, 400);
    assert.equal((await post("/token", "not json")).status, 400);
    assert.equal((await post("/token", [1, 2])).status, 400);
    assert.equal((await post("/token", "x".repeat(9000))).status, 400);
    assert.equal(calls.length, 0);
  });

  it("revokes tokens", async () => {
    await post("/revoke", { token: "r" });
    assert.equal(calls[0].url, REVOKE_URL);
    assert.deepEqual(calls[0].body, { client_id: "public-id", client_secret: "s3cret", token: "r" });
  });

  it("answers unknown routes with 404", async () => {
    assert.equal((await get("/token")).status, 404);
    assert.equal((await post("/login", {})).status, 404);
  });
});

# Sign-in relay (Cloudflare Worker)

FreshBooks only gives tokens to apps that send a *client secret*, and a plugin installed from a public repo can't keep one. This Worker keeps the secret of a single FreshBooks app and does only four things:

| Route | What it does |
|---|---|
| `GET /login` | Sends the browser to the FreshBooks sign-in page, with the `client_id`, the return URL and the PKCE challenge |
| `GET /callback` | Receives the code from FreshBooks and passes it to the plugin, which listens on `127.0.0.1` |
| `POST /token` | Exchanges a code (with its PKCE verifier) or renews a token, adding the secret |
| `POST /revoke` | Revokes a token |

It stores nothing and doesn't log the content of requests. Tokens pass through the Worker on their way to the user's machine, where the plugin keeps them in the Keychain (macOS), with DPAPI (Windows) or in a file with permissions 600 (Linux). A code that someone intercepts is useless without the PKCE verifier, which never leaves the user's machine.

## Deploy it (once, done by the plugin maintainer)

1. **FreshBooks app.** At https://my.freshbooks.com/#/developer, with a business owner account, create an app:
   - Redirect URI: `https://freshbooks-timesheet-auth.<your-subdomain>.workers.dev/callback`. The subdomain is shown in Cloudflare, under *Workers & Pages*.
   - Scopes: `user:profile:read`, `user:time_entries:read`, `user:time_entries:write`, `user:projects:read`, `user:billable_items:read`, `user:clients:read`.
2. **Client ID.** Put it in `FB_CLIENT_ID` in `wrangler.toml`. It is public.
3. **Deploy.** From this folder:

   ```bash
   npx wrangler login                        # opens Cloudflare in the browser
   npx wrangler secret put FB_CLIENT_SECRET  # paste the secret here, never in a chat or a file
   npx wrangler deploy
   ```

   `secret put` first takes the name (`FB_CLIENT_SECRET`, already in the command) and then asks for the value. You can also add it in the Cloudflare dashboard: your Worker → Settings → Variables and Secrets, type *Secret*.
4. **Test.** `https://freshbooks-timesheet-auth.<your-subdomain>.workers.dev/` should answer `freshbooks-timesheet sign-in relay`.
5. **Connect the plugin.** Put that URL in `FB_AUTH_RELAY`, in the defaults in `mcp/ts_config.py`, and release a new plugin version.

To use your own domain, set `REDIRECT_URI` in `wrangler.toml`. It must match the one registered in the app exactly.

## Tests

```bash
node --test test/*.test.js
```

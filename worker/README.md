# Relay de inicio de sesión (Cloudflare Worker)

FreshBooks solo entrega tokens a apps que presentan un *client secret*, y un plugin que se instala desde un repo público no puede guardarlo. Este Worker guarda el secret de una sola app de FreshBooks y hace solo cuatro cosas:

| Ruta | Qué hace |
|---|---|
| `GET /login` | Lleva el navegador a la página de inicio de sesión de FreshBooks, con el `client_id`, la URL de retorno y el desafío PKCE |
| `GET /callback` | Recibe el código de FreshBooks y lo pasa al plugin, que escucha en `127.0.0.1` |
| `POST /token` | Canjea un código (con su verificador PKCE) o renueva un token, agregando el secret |
| `POST /revoke` | Revoca un token |

No guarda nada ni registra el contenido de las peticiones. Los tokens pasan por el Worker en camino a la máquina del usuario, donde el plugin los guarda en el Keychain (macOS), con DPAPI (Windows) o en un archivo con permisos 600 (Linux). El código que intercepte alguien no le sirve sin el verificador PKCE, que nunca sale de la máquina del usuario.

## Publicarlo (una sola vez, lo hace quien mantiene el plugin)

1. **App de FreshBooks.** En https://my.freshbooks.com/#/developer, con una cuenta de dueño de negocio, crea una app:
   - Redirect URI: `https://freshbooks-timesheet-auth.<tu-subdominio>.workers.dev/callback`. El subdominio aparece en Cloudflare, en *Workers & Pages*.
   - Scopes: `user:profile:read`, `user:time_entries:read`, `user:time_entries:write`, `user:projects:read`, `user:billable_items:read`, `user:clients:read`.
2. **Client ID.** Ponlo en `FB_CLIENT_ID` de `wrangler.toml`. Es público.
3. **Publicar.** Desde esta carpeta:

   ```bash
   npx wrangler login                        # abre Cloudflare en el navegador
   npx wrangler secret put FB_CLIENT_SECRET  # pega el secret aquí, no en un chat ni en un archivo
   npx wrangler deploy
   ```

4. **Probar.** `https://freshbooks-timesheet-auth.<tu-subdominio>.workers.dev/` debe responder `freshbooks-timesheet sign-in relay`.
5. **Conectar el plugin.** Pon esa URL en `FB_AUTH_RELAY`, en los valores por defecto de `mcp/ts_config.py`, y publica una versión nueva del plugin.

Para usar un dominio propio, define `REDIRECT_URI` en `wrangler.toml`. Tiene que coincidir exactamente con la registrada en la app.

## Tests

```bash
node --test test/*.test.js
```

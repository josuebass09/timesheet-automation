# Timesheet for FreshBooks

<img src=".claude-plugin/icon.png" alt="" width="96">

**Timesheet for FreshBooks** (`freshbooks-timesheet`) es un plugin de Claude Code que registra las horas de cada día laboral en FreshBooks sin abrir la web. Nada se publica sin tu confirmación.

Este repositorio (`timesheet-automation`) es también su marketplace: el plugin se instala como `freshbooks-timesheet@timesheet-automation`.

No es un producto oficial de FreshBooks ni está afiliado a FreshBooks.

Cada día crea dos entradas de tiempo:
- **Standup**: la reunión diaria. Nombre en `STANDUP_NOTE` (por ejemplo "Acme Standup"), 30 min por defecto.
- **General**: un resumen del trabajo del día, 7.5 h por defecto, escrito a partir de tus sesiones de Claude Code con una línea por categoría:

```
Tickets: PROJ-1423 webhook retry with backoff, tests, PR opened
PR reviews: #805 (error handling), #809 (date picker)
On-call: latency alert in notifications service, root cause + summary
Refinement: PROJ-1450, PROJ-1451 acceptance criteria, estimates
Research: Postgres SKIP LOCKED vs advisory locks
```

## Instalación y configuración

### Limitaciones

- Requiere acceso a la API de FreshBooks. Algunas cuentas de miembro de equipo no pueden crear apps en el portal de desarrolladores.
- Solo ve el trabajo hecho en Claude Code en esa máquina.

### 1. Requisitos

- macOS para el flujo completo: launchd, Keychain y el diálogo de confirmación. En Linux funcionan los comandos y el MCP; la confirmación se hace en la terminal con `run.sh confirm`, y la programación queda a tu cargo (por ejemplo con cron).
- Python 3.9 o superior. No usa dependencias externas.
- Claude Code con sesión iniciada, en la misma máquina donde trabajas.
- Una cuenta de FreshBooks que pueda crear una app de API.

Para comprobarlo, en una terminal:

```bash
python3 --version   # 3.9 o superior
claude --version    # Claude Code instalado y con sesión iniciada
```

Si `python3` no existe, instala las herramientas de línea de comandos de Xcode con `xcode-select --install`.

### 2. Instala el plugin

En Claude Code:

```
/plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
```

Con versiones de Claude Code anteriores a la 2.1.275, hazlo en dos pasos: `/plugin marketplace add josuebass09/timesheet-automation` y luego `/plugin install freshbooks-timesheet@timesheet-automation`. Si después los comandos `/freshbooks-timesheet:*` no aparecen, reinicia Claude Code.

### 3. Ejecuta la configuración guiada

```
/freshbooks-timesheet:setup
```

Te pregunta el nombre de la entrada del standup (por ejemplo "Acme Standup") y luego:
- crea `~/.config/timesheet/` con `config.env`, `style.md` y `holidays.txt`;
- instala el trabajo de launchd que corre de lunes a viernes a las 17:30.

### 4. Crea la app de FreshBooks y autorízala

1. Entra a https://my.freshbooks.com/#/developer y crea una app.
2. Como *Redirect URI* pon `https://localhost/callback`.
3. Activa los scopes `user:profile:read`, `user:time_entries:read`, `user:time_entries:write`, `user:projects:read`, `user:billable_items:read` y `user:clients:read`.
4. En una terminal, ejecuta:

   ```bash
   python3 ~/.config/timesheet/app/mcp/freshbooks.py auth
   ```

5. Pega el *Client ID* y el *Client Secret*.
6. Abre la URL que muestra y aprueba el acceso. El navegador va a fallar al cargar `https://localhost/callback`; es lo esperado.
7. Copia la URL completa de la barra de direcciones y pégala en la terminal.

Los tokens quedan en el Keychain, en el ítem `timesheet-freshbooks`.

### 5. Elige negocio, proyecto y servicios

Vuelve a Claude Code y dile que ya terminaste la autorización. `/freshbooks-timesheet:setup` ejecuta `discover`, te muestra tus negocios, proyectos y servicios, y guarda en `config.env` los que elijas: el servicio para el standup y el servicio para General. Al final confirma con `timesheet_status` que todo está listo.

### 6. Prueba

1. `/freshbooks-timesheet:draft` muestra la nota de hoy sin publicar nada.
2. Para lanzar la ejecución programada en este momento:

   ```bash
   launchctl kickstart -k gui/$(id -u)/com.timesheet-automation
   ```

3. Aparece el diálogo de confirmación. Presiona **Later** para probar sin publicar, o **Publish** para registrar el día de verdad. Si publicaste por error, lo deshaces con `/freshbooks-timesheet:undo FECHA`.

La primera vez, macOS puede pedir permiso para mostrar notificaciones o para que `osascript` controle *System Events*. Acéptalo; sin eso no aparecen el diálogo ni los avisos.

### 7. Personaliza (opcional)

- `~/.config/timesheet/style.md`: pon 1 o 2 notas tuyas para que la redacción se parezca a la tuya.
- `~/.config/timesheet/holidays.txt`: tus feriados y vacaciones, una fecha por línea.
- `~/.config/timesheet/config.env`: duraciones, hora de inicio, idioma y filtros. Ver [Configuración](#configuración).

### Uso diario

De lunes a viernes a las 17:30 aparece un diálogo con la nota del día, que puedes editar:
- **Publish**: crea las dos entradas en FreshBooks.
- **Later**: el borrador queda pendiente. Pasa lo mismo si no respondes antes de `CONFIRM_TIMEOUT`.
- **Skip**: ese día no se registra y no vuelve a preguntar.

Los días laborales sin registrar de los últimos `BACKFILL_DAYS` días se ofrecen en la siguiente ejecución. Al abrir Claude Code, el plugin avisa si hay borradores pendientes.

| Comando | Qué hace |
|---|---|
| `/freshbooks-timesheet:draft [FECHA] [post]` | Escribe la nota del día; con `post` la manda a confirmación |
| `/freshbooks-timesheet:hours [DESDE] [HASTA]` | Horas por día y días faltantes; por defecto, la semana actual |
| `/freshbooks-timesheet:confirm` | Revisa y confirma los borradores pendientes |
| `/freshbooks-timesheet:undo FECHA` | Borra las entradas que creó el plugin ese día |
| `/freshbooks-timesheet:setup` | Configuración inicial; se puede repetir |

También funciona en lenguaje natural: "¿cuántas horas llevo esta semana?", "redacta mi timesheet de ayer".

Ninguna ruta publica sin **Publish**: ni la ejecución programada, ni los comandos, ni el MCP.

### Configuración

Todo vive en `~/.config/timesheet/`, fuera del plugin, así que las actualizaciones no lo tocan.

| Variable (`config.env`) | Por defecto | Uso |
|---|---|---|
| `STANDUP_NOTE` | `Daily Standup` | Nota de la entrada del standup |
| `STANDUP_MINUTES` / `GENERAL_MINUTES` | `30` / `450` | Duración de cada entrada |
| `DAY_START` | `09:00` | Hora de inicio de las entradas |
| `TIMESHEET_LANG` | `English` | Idioma de la nota |
| `TIMESHEET_JIRA_KEYS` | vacío | Prefijos de tickets que cuentan, por ejemplo `PROJ,OPS` |
| `TIMESHEET_EXCLUDE` | vacío | Carpetas de proyectos personales que se ignoran |
| `BACKFILL_DAYS` | `3` | Días hacia atrás que se revisan |
| `CONFIRM_TIMEOUT` | `1800` | Segundos que espera el diálogo |

Otros archivos:
- `style.md`: notas de ejemplo que imita la redacción. Las reglas están en `mcp/note_format.md`.
- `holidays.txt`: feriados y vacaciones, una fecha por línea.
- Logs: `~/Library/Logs/timesheet.log` en macOS y `~/.local/state/timesheet.log` en Linux.
- Tokens: en macOS van en el Keychain (`timesheet-freshbooks`); en Linux, en un archivo con permisos 600. El refresh token de FreshBooks es de un solo uso y se rota en cada uso.
- Horario: `launchd/com.timesheet-automation.plist`. Después de cambiarlo, vuelve a correr `/freshbooks-timesheet:setup`.

### Alternativa: sin plugin (solo MCP)

Reemplaza los pasos 2 y 3:

```bash
git clone https://github.com/josuebass09/timesheet-automation.git ~/timesheet-automation
~/timesheet-automation/scripts/setup.sh --with-mcp   # config + ejecución diaria + registra el MCP en Claude Code
```

Clona el repo fuera de Documents, Desktop y Downloads: la protección de privacidad de macOS impide que launchd ejecute scripts ahí.

Después sigue los pasos 4 y 5. Sin el plugin no existe `/freshbooks-timesheet:setup`, así que en el paso 5 ejecuta `python3 ~/timesheet-automation/mcp/freshbooks.py discover` y completa los `FB_*` de `~/.config/timesheet/config.env` a mano.

El MCP también funciona en Claude Desktop y otros clientes MCP: ver [mcp/README.md](mcp/README.md).

### Terminal

`run.sh` está en `~/.config/timesheet/app/run.sh`:

| Comando | Qué hace |
|---|---|
| `run.sh` | Hoy y días faltantes, con confirmación (lo que ejecuta launchd) |
| `run.sh confirm [FECHA]` | Reabre la confirmación de los borradores pendientes |
| `run.sh regen FECHA` | Descarta el borrador o el Skip de ese día y genera uno nuevo |
| `run.sh draft [FECHA]` | Muestra la nota y el payload, sin publicar |
| `run.sh hours [DESDE] [HASTA]` | Horas por día |
| `run.sh undo [FECHA]` | Borra las entradas que creó la herramienta ese día |

### Cómo funciona

| Pieza | Rol |
|---|---|
| `mcp/` | Servidor MCP, el núcleo: digest de sesiones, cliente de FreshBooks, diálogo de confirmación. Ver [mcp/README.md](mcp/README.md) |
| `skills/` | Los comandos `/freshbooks-timesheet:*` |
| `hooks/` | Al iniciar una sesión, avisa de pendientes y mantiene `~/.config/timesheet/app` apuntando a la versión instalada |
| `scripts/setup.sh` + `launchd/` | Config local y ejecución diaria (`~/.config/timesheet/app/run.sh`) |
| `.claude-plugin/` | Manifiesto del plugin y marketplace |

La ejecución diaria arma el digest en Python y le pide la nota a `claude -p`. Si ese día no hubo sesiones, no llama a Claude.

### Tests

```bash
python3 -m unittest discover -s mcp/tests && python3 -m unittest discover -s tests
claude plugin validate .
```

### Si algo falla

- Logs: `~/Library/Logs/timesheet.log` (flujo) y `~/Library/Logs/timesheet.launchd.log` (launchd).
- Estado del trabajo programado: `launchctl print gui/$(id -u)/com.timesheet-automation`.
- Estado de la configuración: pregúntale a Claude "¿está listo el timesheet?"; usa `timesheet_status` y te dice qué falta.
- Si la Mac estaba dormida a las 17:30, el trabajo corre al despertarla. Si estaba apagada, el día faltante se ofrece en la siguiente ejecución.

### Desinstalar

```bash
launchctl bootout gui/$(id -u)/com.timesheet-automation
rm ~/Library/LaunchAgents/com.timesheet-automation.plist
security delete-generic-password -s timesheet-freshbooks
rm -rf ~/.config/timesheet
```

Y en Claude Code: `/plugin uninstall freshbooks-timesheet`. Si instalaste sin plugin, en su lugar: `claude mcp remove -s user timesheet` y borra el repo clonado.

## Licencia

[MIT](LICENSE)

El ícono usa `clock-check` de [Tabler Icons](https://tabler.io/icons) (MIT, © Paweł Kuna; ver [.claude-plugin/icon-LICENSE.txt](.claude-plugin/icon-LICENSE.txt)).

# timesheet-automation

<img src=".claude-plugin/icon.png" alt="" width="96">

Plugin de Claude Code que registra las horas de cada día laboral en FreshBooks sin abrir la web. Nada se publica sin tu confirmación.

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

## Instalación

En Claude Code:

```
/plugin install timesheet --marketplace josuebass09/timesheet-automation
/timesheet:setup
```

Con versiones anteriores a la 2.1.275, primero agrega el marketplace: `/plugin marketplace add josuebass09/timesheet-automation` y luego `/plugin install timesheet@timesheet-automation`.

`/timesheet:setup` te guía paso a paso:
1. Crea la config local y pregunta el nombre del standup.
2. Instala la ejecución diaria (macOS).
3. Autoriza FreshBooks con una app del [portal de desarrolladores](https://my.freshbooks.com/#/developer).
4. Elige el negocio, el proyecto y los servicios.

## Uso diario

De lunes a viernes a las 17:30 aparece un diálogo con la nota del día, que puedes editar:
- **Publish**: crea las dos entradas en FreshBooks.
- **Later**: el borrador queda pendiente. Pasa lo mismo si no respondes antes de `CONFIRM_TIMEOUT`.
- **Skip**: ese día no se registra y no vuelve a preguntar.

Los días laborales sin registrar de los últimos `BACKFILL_DAYS` días se ofrecen en la siguiente ejecución. Al abrir Claude Code, el plugin avisa si hay borradores pendientes.

| Comando | Qué hace |
|---|---|
| `/timesheet:draft [FECHA] [post]` | Escribe la nota del día; con `post` la manda a confirmación |
| `/timesheet:hours [DESDE] [HASTA]` | Horas por día y días faltantes; por defecto, la semana actual |
| `/timesheet:confirm` | Revisa y confirma los borradores pendientes |
| `/timesheet:undo FECHA` | Borra las entradas que creó el plugin ese día |
| `/timesheet:setup` | Configuración inicial; se puede repetir |

También funciona en lenguaje natural: "¿cuántas horas llevo esta semana?", "redacta mi timesheet de ayer".

Ninguna ruta publica sin **Publish**: ni la ejecución programada, ni los comandos, ni el MCP.

## Cómo funciona

| Pieza | Rol |
|---|---|
| `mcp/` | Servidor MCP, el núcleo: digest de sesiones, cliente de FreshBooks, diálogo de confirmación. Ver [mcp/README.md](mcp/README.md) |
| `skills/` | Los comandos `/timesheet:*` |
| `hooks/` | Al iniciar una sesión, avisa de pendientes y mantiene `~/.config/timesheet/app` apuntando a la versión instalada |
| `scripts/setup.sh` + `launchd/` | Config local y ejecución diaria (`~/.config/timesheet/app/run.sh`) |
| `.claude-plugin/` | Manifiesto del plugin y marketplace |

La ejecución diaria arma el digest en Python y le pide la nota a `claude -p`. Si ese día no hubo sesiones, no llama a Claude.

## Requisitos

- macOS para el flujo completo: launchd, Keychain y el diálogo de confirmación. En Linux funcionan los comandos y el MCP; la confirmación se hace en la terminal con `run.sh confirm`, y la programación queda a tu cargo (por ejemplo con cron).
- Python 3.9 o superior. No usa dependencias externas.
- Claude Code con sesión iniciada, en la misma máquina donde trabajas.
- Una cuenta de FreshBooks que pueda crear una app de API.

## Sin plugin (solo MCP)

```bash
git clone https://github.com/josuebass09/timesheet-automation.git ~/timesheet-automation
~/timesheet-automation/scripts/setup.sh --with-mcp   # config + ejecución diaria + registra el MCP en Claude Code
```

El MCP también funciona en Claude Desktop y otros clientes MCP: ver [mcp/README.md](mcp/README.md). En macOS, clona el repo fuera de Documents, Desktop y Downloads, porque la protección de privacidad del sistema impide que launchd ejecute scripts ahí.

## Terminal

`run.sh` está en `~/.config/timesheet/app/run.sh`:

| Comando | Qué hace |
|---|---|
| `run.sh` | Hoy y días faltantes, con confirmación (lo que ejecuta launchd) |
| `run.sh confirm [FECHA]` | Reabre la confirmación de los borradores pendientes |
| `run.sh regen FECHA` | Descarta el borrador o el Skip de ese día y genera uno nuevo |
| `run.sh draft [FECHA]` | Muestra la nota y el payload, sin publicar |
| `run.sh hours [DESDE] [HASTA]` | Horas por día |
| `run.sh undo [FECHA]` | Borra las entradas que creó la herramienta ese día |

## Configuración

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
- Horario: `launchd/com.timesheet-automation.plist`. Después de cambiarlo, vuelve a correr `/timesheet:setup`.

## Limitaciones

- Requiere acceso a la API de FreshBooks. Algunas cuentas de miembro de equipo no pueden crear apps en el portal de desarrolladores.
- Solo ve el trabajo hecho en Claude Code en esa máquina.

## Tests

```bash
python3 -m unittest discover -s mcp/tests && python3 -m unittest discover -s tests
claude plugin validate .
```

## Licencia

[MIT](LICENSE)

El ícono usa `clock-check` de [Tabler Icons](https://tabler.io/icons) (MIT, © Paweł Kuna; ver [.claude-plugin/icon-LICENSE.txt](.claude-plugin/icon-LICENSE.txt)).

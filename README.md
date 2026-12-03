# timesheet-automation

Registra las horas de cada día laboral en FreshBooks sin abrir la web. Nada se publica sin confirmación.

Cada día crea dos entradas de tiempo:
- **Standup**: la reunión diaria. Nombre en `STANDUP_NOTE` (por ejemplo "Acme Standup"), 30 min por defecto.
- **General**: un resumen del trabajo del día, 7.5 h por defecto. Lo escribe la skill `/timesheet` de Claude Code a partir de las sesiones de ese día, con una línea por categoría:

```
Tickets: PROJ-1423 webhook retry with backoff, tests, PR opened
PR reviews: #805 (error handling), #809 (date picker)
On-call: latency alert in notifications service, root cause + summary
Refinement: PROJ-1450, PROJ-1451 acceptance criteria, estimates
Research: Postgres SKIP LOCKED vs advisory locks
```

## Cómo funciona

1. Un agente de launchd lo ejecuta de lunes a viernes a las 17:30.
2. Claude Code lee las sesiones del día y genera la nota, que se guarda como borrador pendiente.
3. Un diálogo muestra la nota editable:
   - **Publish**: crea las dos entradas en FreshBooks.
   - **Later**: el borrador sigue pendiente. Pasa lo mismo si nadie responde antes de `CONFIRM_TIMEOUT`.
   - **Skip**: ese día no se registra y no se vuelve a preguntar.
4. Los días laborales sin registrar de los últimos `BACKFILL_DAYS` días se ofrecen en la siguiente ejecución.

Ninguna ruta publica sin **Publish**: ni el agente programado, ni la skill, ni el MCP.

## Requisitos

- macOS para el flujo completo: launchd para programarlo, Keychain para los tokens y el diálogo de confirmación. En Linux funcionan la CLI y el MCP; la confirmación se hace en la terminal con `./run.sh confirm`.
- Python 3.9 o superior. No usa dependencias externas.
- [Claude Code](https://claude.com/claude-code) instalado y con sesión iniciada. Las sesiones de trabajo deben ocurrir en la misma máquina.
- Una cuenta de FreshBooks que pueda crear una app de API en el [portal de desarrolladores](https://my.freshbooks.com/#/developer).

## Instalación

```bash
git clone https://github.com/josuebass09/timesheet-automation.git ~/timesheet-automation
cd ~/timesheet-automation && ./install.sh     # skill + config + MCP + launchd; pregunta el nombre del standup
python3 skill/scripts/freshbooks.py auth      # una sola vez (OAuth)
python3 skill/scripts/freshbooks.py discover  # muestra los ids para ~/.config/timesheet/config.env
./run.sh draft                                # muestra la nota y el payload, sin publicar
```

- En macOS, clona el repo fuera de Documents, Desktop y Downloads: la protección de privacidad del sistema impide que launchd ejecute scripts ahí.
- Para `auth`, crea la app con redirect `https://localhost/callback`. Al aprobar, el navegador no carga esa página: copia la URL de la barra de direcciones y pégala en la terminal.
- Con `discover` obtienes los valores de `FB_BUSINESS_ID`, `FB_IDENTITY_ID`, `FB_PROJECT_ID` y los servicios para el standup (`FB_SERVICE_MEETING_ID`) y para General (`FB_SERVICE_GENERAL_ID`).

## Comandos

| Comando | Qué hace |
|---|---|
| `./run.sh` | Hoy y días faltantes, con confirmación (lo mismo que hace launchd) |
| `./run.sh confirm [FECHA]` | Reabre la confirmación de los borradores pendientes |
| `./run.sh regen FECHA` | Descarta el borrador o el Skip de ese día y genera uno nuevo |
| `./run.sh draft [FECHA]` | Muestra la nota y el payload, sin publicar |
| `./run.sh hours [DESDE] [HASTA]` | Horas por día (ok / partial / missing); por defecto, la semana actual |
| `./run.sh undo [FECHA]` | Borra las entradas que creó la herramienta ese día |
| `/timesheet [FECHA]` en Claude Code | Muestra la nota; con `post` la manda a confirmación |

## MCP `timesheet`

`install.sh` lo registra en Claude Code con `claude mcp add -s user timesheet`. Corre en local, usa solo la librería estándar de Python y no envía datos a terceros. Herramientas:

- `timesheet_hours`: horas por día y días faltantes ("¿cuántas horas llevo esta semana?")
- `timesheet_entries`: entradas de un día
- `timesheet_pending`: borradores que esperan confirmación
- `timesheet_submit`: manda una nota a confirmación; publica solo con Publish
- `timesheet_undo`: borra las entradas que creó la herramienta ese día

## Configuración

Todo vive en `~/.config/timesheet/config.env`, que no forma parte del repo. Ver `config.example.env`.

| Variable | Por defecto | Uso |
|---|---|---|
| `STANDUP_NOTE` | `Daily Standup` | Nota de la entrada del standup. Sin prompt: `STANDUP_NOTE="Acme Standup" ./install.sh` |
| `STANDUP_MINUTES` / `GENERAL_MINUTES` | `30` / `450` | Duración de cada entrada |
| `DAY_START` | `09:00` | Hora de inicio de las entradas |
| `TIMESHEET_LANG` | `English` | Idioma de la nota |
| `TIMESHEET_JIRA_KEYS` | vacío | Prefijos de tickets que cuentan, por ejemplo `PROJ,OPS` |
| `TIMESHEET_EXCLUDE` | vacío | Carpetas de proyectos personales que se ignoran |
| `BACKFILL_DAYS` | `3` | Días hacia atrás que se revisan |
| `CONFIRM_TIMEOUT` | `1800` | Segundos que espera el diálogo |

Otros ajustes:
- Feriados y vacaciones: una fecha por línea en `holidays.txt`.
- Estilo de la nota: `skill/style.md`; conviene poner ahí ejemplos propios.
- Horario de ejecución: `launchd/*.plist` (vuelve a correr `./install.sh` después de cambiarlo).
- Logs: `~/Library/Logs/timesheet.log` en macOS y `~/.local/state/timesheet.log` en Linux.
- Tokens: en macOS van en el Keychain (`timesheet-freshbooks`); en Linux, en un archivo con permisos 600. El refresh token de FreshBooks es de un solo uso y se rota en cada uso.

## Limitaciones

- Requiere acceso a la API de FreshBooks. Algunas cuentas de miembro de equipo no pueden crear apps en el portal de desarrolladores; para esos casos no hay alternativa por ahora.
- Solo ve el trabajo hecho en Claude Code en esa máquina.

## Tests

```bash
python3 -m unittest discover -s tests
```

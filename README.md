# timesheet-automation

Registra cada día laboral en FreshBooks, sin abrir la web y **solo con tu confirmación**:
- **Standup**: servicio Reunión, 30 min. El nombre sale de `STANDUP_NOTE` (por ejemplo "Acme Standup")
- **General**: una línea por categoría que escribe la skill `/timesheet` a partir de tus sesiones de Claude Code del día, 7.5 h

```
Tickets: PROJ-1423 webhook retry with backoff, tests, PR opened
PR reviews: #805 (error handling), #809 (date picker)
On-call: latency alert in notifications service, root cause + summary
Refinement: PROJ-1450, PROJ-1451 acceptance criteria, estimates
Research: Postgres SKIP LOCKED vs advisory locks
```

## Cómo funciona

1. launchd lo corre de lunes a viernes a las 17:30.
2. Claude lee tus sesiones del día y genera la nota. Se guarda como borrador pendiente.
3. Aparece un diálogo con la nota editable:
   - **Publish**: sube ambas entradas.
   - **Later**: el borrador queda pendiente. También pasa si no respondes en 30 min.
   - **Skip**: ese día no se registra y no vuelve a preguntar.
4. Los días laborales que falten (de los últimos `BACKFILL_DAYS` días) se ofrecen otra vez en la siguiente corrida.

Nada se publica sin presionar **Publish**, ni desde el cron ni desde el MCP.

## Instalación (Mac de trabajo)

```bash
git clone <repo> ~/timesheet-automation      # fuera de Documents/Desktop/Downloads
cd ~/timesheet-automation && ./install.sh     # skill + config + MCP + launchd; pregunta el nombre del standup
python3 skill/scripts/freshbooks.py auth      # una sola vez (OAuth)
python3 skill/scripts/freshbooks.py discover  # copia los ids a ~/.config/timesheet/config.env
./run.sh draft                                # revisa la nota y el payload, sin publicar
```

En `auth`: crea la app en https://my.freshbooks.com/#/developer con redirect `https://localhost/callback`. Después de aprobar, el navegador no carga la página: copia esa URL y pégala en la terminal.

Si tu cuenta de miembro de equipo no tiene portal de desarrollador, el plan B es Playwright con la sesión del navegador. Todavía no está implementado.

## Comandos

| Comando | Qué hace |
|---|---|
| `./run.sh` | Hoy + días faltantes, con diálogo de confirmación (lo mismo que hace launchd) |
| `./run.sh confirm [FECHA]` | Reabre el diálogo de los borradores pendientes |
| `./run.sh regen FECHA` | Descarta el borrador o el Skip de ese día y genera uno nuevo |
| `./run.sh draft [FECHA]` | Muestra la nota y el payload, sin publicar |
| `./run.sh hours [DESDE] [HASTA]` | Horas por día (ok / partial / missing); por defecto, la semana actual |
| `./run.sh undo [FECHA]` | Borra las entradas que creó la herramienta ese día |
| `/timesheet [FECHA]` en Claude Code | Muestra la nota; con `post` la envía al diálogo |

## MCP `timesheet` (Claude Code)

`install.sh` lo registra con `claude mcp add -s user timesheet`. Es local y usa solo la librería estándar de Python; ningún tercero accede a tu cuenta. Herramientas:

- `timesheet_hours`: horas por día y días faltantes ("¿cuántas horas llevo esta semana?")
- `timesheet_entries`: entradas de un día
- `timesheet_pending`: borradores esperando confirmación
- `timesheet_submit`: envía una nota al diálogo de confirmación; publica solo con Publish
- `timesheet_undo`: borra lo que creó la herramienta ese día

## Ajustes

- Feriados y vacaciones: una fecha por línea en `holidays.txt`.
- Redacción de la nota: `skill/style.md`.
- Nombre del standup (`STANDUP_NOTE`), horario, duraciones, idioma y tiempo de espera del diálogo: `~/.config/timesheet/config.env`. Para fijar el nombre sin prompt: `STANDUP_NOTE="Acme Standup" ./install.sh`.
- Logs: `~/Library/Logs/timesheet.log`.
- Los tokens van en el Keychain (`timesheet-freshbooks`). El refresh token de FreshBooks es de un solo uso y se rota en cada uso.

## Tests

```bash
python3 -m unittest discover -s tests
```

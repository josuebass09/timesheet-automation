# Timesheet MCP

Servidor MCP local para redactar, revisar y registrar horas en FreshBooks a partir de las sesiones de Claude Code. Funciona en macOS, Linux y Windows, usa solo la librería estándar de Python (3.9+) y no envía datos a terceros. Ninguna herramienta publica sin que el usuario presione **Publish** en el diálogo de confirmación.

## Instalación

Requiere una app de API de FreshBooks ([portal de desarrolladores](https://my.freshbooks.com/#/developer), redirect `https://localhost/callback`).

```bash
python3 mcp/freshbooks.py auth       # una sola vez; tokens en Keychain (macOS), archivo 600 (Linux) o DPAPI (Windows)
python3 mcp/freshbooks.py discover   # ids para config.env
```

**Claude Code**

```bash
claude mcp add -s user timesheet -- python3 /ruta/a/timesheet-automation/mcp/server.py
```

En Windows usa `py` (o `python`) en lugar de `python3`, aquí y en el resto de los comandos. En PowerShell, un comando que empieza con una ruta entre comillas necesita `&` al inicio.

**Claude Desktop** (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "timesheet": {
      "command": "python3",
      "args": ["/ruta/a/timesheet-automation/mcp/server.py"]
    }
  }
}
```

La configuración se lee de `config.env` en `~/.config/timesheet` (macOS y Linux) o `%APPDATA%\timesheet` (Windows); ver `config.example.env` en la raíz del repo). `scripts/setup.py --with-mcp` la crea, registra el servidor en Claude Code e instala la ejecución diaria. Con el plugin no hace falta registrarlo: el plugin trae su propio `.mcp.json`.

## Uso

En Claude Code, el prompt `/mcp__timesheet__daily_note` hace todo el flujo: arma el digest, escribe la nota, la muestra y la manda a confirmación. También funciona en lenguaje natural: "redacta mi timesheet de hoy", "¿cuántas horas llevo esta semana?".

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `timesheet_status` | Revisa la instalación: autorización de FreshBooks, ids faltantes, nombre del standup, borradores pendientes y próximos pasos |
| `timesheet_digest` | Resumen de las sesiones de Claude Code de un día, junto con las instrucciones para escribir la nota |
| `timesheet_submit` | Abre el diálogo de confirmación con la nota editable; publica el standup y General solo con Publish |
| `timesheet_hours` | Horas por día entre dos fechas (ok / partial / missing / off) |
| `timesheet_entries` | Entradas de FreshBooks de un día |
| `timesheet_pending` | Borradores que esperan confirmación |
| `timesheet_save_draft` | Guarda la versión del usuario como borrador, sin publicar; si se publica con cambios, sirve de ejemplo para las próximas notas |
| `timesheet_undo` | Borra las entradas que creó la herramienta ese día |

Prompt: `daily_note` (argumento opcional `date`).

## Archivos

| Archivo | Rol |
|---|---|
| `server.py` | Servidor MCP (stdio, JSON-RPC) |
| `digest.py` | Lee `~/.claude/projects/**/*.jsonl` y resume la actividad de un día; redacta secretos e ignora las propias peticiones de timesheet |
| `note_format.md` | Reglas de la nota (fuente única para el MCP, la skill y el flujo programado) |
| `notes.py` | Combina reglas, ejemplos de estilo y las correcciones recientes del usuario (`adjustments.jsonl`); arma el prompt del flujo programado |
| `freshbooks.py` | Cliente de la API de FreshBooks y CLI (`auth`, `discover`, `list`, `hours`, `post`, `undo`) |
| `confirm.py` | Diálogo de confirmación y avisos: AppleScript (macOS), `zenity` (Linux), Windows Forms (Windows) o terminal |
| `scheduler.py` | Ejecución diaria: launchd, timer de systemd de usuario o Programador de tareas |
| `launcher.py` | Lanzador fijo `run.py` + `app-root.txt` para que la tarea diaria siga las actualizaciones del plugin |
| `timesheet.py` | Flujo diario y CLI: generar → borrador → confirmar → publicar |
| `ts_config.py` | Config, rutas por sistema, feriados, días laborales y locks de archivo |

## Tests

```bash
python3 -m unittest discover -s mcp/tests
```

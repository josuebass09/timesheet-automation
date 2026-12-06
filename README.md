# Timesheet for FreshBooks

<img src=".claude-plugin/icon.png" alt="" width="96">

[![tests](https://github.com/josuebass09/timesheet-automation/actions/workflows/tests.yml/badge.svg)](https://github.com/josuebass09/timesheet-automation/actions/workflows/tests.yml)

**Timesheet for FreshBooks** (`freshbooks-timesheet`) es un plugin de Claude Code que registra tus horas de cada día laboral en FreshBooks sin abrir la web. Nada se publica sin tu confirmación.

Funciona solo en **Claude Code** (terminal, extensiones de IDE o la pestaña Code de la app de escritorio), en **macOS, Linux y Windows**. No es un producto oficial de FreshBooks ni está afiliado a FreshBooks.

**Qué hace.** De lunes a viernes a las 17:30:

1. Lee tus sesiones de Claude Code del día y Claude escribe un resumen.
2. Abre una ventana con el resumen, que puedes editar.
3. Si presionas **Publish**, crea dos entradas en FreshBooks:
   - **Standup**: la reunión diaria, 30 min. El nombre lo eliges tú, por ejemplo "Acme Standup".
   - **General**: el resumen del día, 7.5 h, por secciones y en el estilo de tus ejemplos:

```
Ticket Work
- PROJ-1423: Implemented webhook retry with backoff, including tests; opened PR.

Reviews
- Conducted code and peer reviews: #805, #809, #812

On-Call
- Analyzed a latency alert in the notifications service; identified the root cause and wrote a summary.

Refinement
- Defined acceptance criteria and estimates for PROJ-1450 and PROJ-1451.

Investigation
- Compared caching strategies to reduce API response times.
```

## Instalación y configuración

### Antes de empezar

Necesitas:
- Claude Code con sesión iniciada, en la computadora donde trabajas. El plugin solo ve el trabajo hecho en Claude Code en esa computadora.
- Python 3.9 o superior. No usa dependencias externas.
- Una cuenta de FreshBooks con acceso al proyecto donde registras tus horas. No hace falta crear nada en FreshBooks: el plugin abre su página de inicio de sesión en tu navegador.

No funciona en el chat de claude.ai ni en Cowork, porque necesita un servidor MCP local y las sesiones de Claude Code guardadas en tu computadora.

Sigue la guía de tu sistema: [macOS](#instalación-en-macos), [Linux](#instalación-en-linux) o [Windows](#instalación-en-windows).

### Instalación en macOS

1. **Comprueba Python y Claude Code** en Terminal:

   ```bash
   python3 --version   # 3.9 o superior
   claude --version
   ```

   Si `python3` no existe, instálalo con `xcode-select --install` (trae la 3.9) o con `brew install python`.

2. **Instala el plugin** en Claude Code:

   ```
   /plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
   ```

   Cuando pida **Python command**, deja `python3`.

3. **Ejecuta la configuración guiada** en Claude Code:

   ```
   /freshbooks-timesheet:setup
   ```

   Te lleva por tres partes:
   - **Configuración local.** Te pregunta el nombre del standup, crea la carpeta `~/.config/timesheet` e instala el agente de launchd que corre de lunes a viernes a las 17:30.
   - **Inicio de sesión en FreshBooks.** Se abre FreshBooks en tu navegador: inicia sesión con tu cuenta y presiona **Allow**. Si no se abre, Claude te muestra el enlace. Los tokens quedan en tu llavero como `timesheet-freshbooks`.
   - **Negocio, proyecto y servicios.** Te muestra tus negocios, proyectos y servicios para que elijas, guarda la configuración y confirma que todo está listo.

4. **Prueba.** `/freshbooks-timesheet:draft` redacta la nota de hoy y la abre en la ventana de confirmación; presiona **Later** para probar sin publicar. Para lanzar la ejecución diaria completa ahora mismo:

   ```bash
   launchctl kickstart -k gui/$(id -u)/com.timesheet-automation
   ```

   Aparece la ventana de confirmación; presiona **Later** para probar sin publicar. La primera vez, macOS puede pedir permiso para que `osascript` controle *System Events*: acéptalo.

Qué saber en macOS:
- Corre solo con tu sesión iniciada. Si la Mac estaba dormida a las 17:30, corre al despertar. Si estaba apagada, ese día se ofrece en la siguiente ejecución.
- En la ventana, Return presiona **Publish**; Option+Return agrega un salto de línea.
- Los avisos salen con el nombre *Editor de Scripts*. Si no los ves, actívalos en Configuración del Sistema → Notificaciones.
- El agente guarda el `PATH` de tu sesión para encontrar `claude`, y `node` si instalaste Claude Code con npm. Si cambias de versión de Node o mueves `claude`, vuelve a ejecutar el setup.
- Edita `config.env` con `nano`, no con TextEdit: TextEdit puede cambiar las comillas y romper el archivo.

### Instalación en Linux

Necesita un escritorio (GNOME, KDE, Cinnamon, etc.) con systemd.

1. **Instala Python, `zenity` (la ventana de confirmación) y `notify-send` (los avisos):**

   ```bash
   sudo apt install python3 zenity libnotify-bin   # Debian, Ubuntu, Linux Mint
   sudo dnf install python3 zenity libnotify       # Fedora
   sudo pacman -S python zenity libnotify          # Arch
   ```

   Comprueba `python3 --version` (3.9 o superior; Ubuntu 20.04 trae la 3.8, que no sirve) y `claude --version`.

2. **Instala el plugin** en Claude Code:

   ```
   /plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
   ```

   Cuando pida **Python command**, deja `python3`.

3. **Ejecuta la configuración guiada** con Claude Code abierto en una terminal de tu escritorio, no por SSH. La ejecución diaria necesita las variables de tu sesión gráfica para abrir la ventana.

   ```
   /freshbooks-timesheet:setup
   ```

   Te lleva por tres partes:
   - **Configuración local.** Te pregunta el nombre del standup, crea la carpeta `~/.config/timesheet` e instala el timer de systemd de usuario que corre de lunes a viernes a las 17:30. Si muestra avisos sobre `zenity`, `notify-send` o la sesión gráfica, resuélvelos y vuelve a ejecutarlo.
   - **Inicio de sesión en FreshBooks.** Se abre FreshBooks en tu navegador: inicia sesión con tu cuenta y presiona **Allow**. Si no se abre, Claude te muestra el enlace. Los tokens quedan en `~/.config/timesheet/tokens.json` con permisos 600. No están cifrados, así que conviene tener el disco cifrado.
   - **Negocio, proyecto y servicios.** Te muestra tus negocios, proyectos y servicios para que elijas, guarda la configuración y confirma que todo está listo.

4. **Prueba.** `/freshbooks-timesheet:draft` redacta la nota de hoy y la abre en la ventana de confirmación; presiona **Later** para probar sin publicar. Para lanzar la ejecución diaria completa ahora mismo:

   ```bash
   systemctl --user start --no-block timesheet-automation.service
   ```

   Aparece la ventana de confirmación; presiona **Later** para probar sin publicar.

Qué saber en Linux:
- Corre mientras tu sesión está abierta. Si la computadora estaba apagada o suspendida a las 17:30, corre al volver a iniciar sesión.
- La ventana tiene dos pasos: editas la nota y presionas **Continue**, y luego eliges **Publish** o **Save for later**. Ambos guardan tus cambios; el **Later** del primer paso deja el borrador como estaba.
- Sin `zenity` o sin escritorio no puede preguntar y deja el borrador pendiente. Confírmalo con `/freshbooks-timesheet:confirm`.
- Si cambias de escritorio, o de X11 a Wayland, vuelve a ejecutar el setup.
- Sin systemd (contenedores, o WSL sin systemd activado), el setup sugiere una línea para cron. Desde cron no se abre la ventana, así que confirma con `/freshbooks-timesheet:confirm`.

### Instalación en Windows

Los comandos son para **PowerShell**. La versión para Windows todavía no se ha probado en una computadora real; si algo falla, abre un [issue](https://github.com/josuebass09/timesheet-automation/issues) con el log.

1. **Instala Python 3.9 o superior** desde [python.org](https://www.python.org/downloads/) (deja marcado *py launcher*) o con:

   ```powershell
   winget install Python.Python.3.12
   ```

   Abre una ventana nueva de PowerShell y comprueba `py --version` y `claude --version`. Evita el Python de Microsoft Store: guarda lo que escribe en `%APPDATA%` en otra carpeta.

2. **Instala el plugin** en Claude Code:

   ```
   /plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
   ```

   Cuando pida **Python command**, escribe `py`. Si lo dejaste en `python3`, cámbialo en `/config` (Timesheet for FreshBooks → Python command) y reinicia Claude Code.

3. **Ejecuta la configuración guiada** en Claude Code:

   ```
   /freshbooks-timesheet:setup
   ```

   Te lleva por tres partes:
   - **Configuración local.** Te pregunta el nombre del standup, crea la carpeta `%APPDATA%\timesheet` y la tarea `timesheet-automation` del Programador de tareas, que corre de lunes a viernes a las 17:30.
   - **Inicio de sesión en FreshBooks.** Se abre FreshBooks en tu navegador: inicia sesión con tu cuenta y presiona **Allow**. Si no se abre, Claude te muestra el enlace. Los tokens quedan en `%APPDATA%\timesheet\tokens.dpapi`, cifrados con DPAPI para tu usuario de Windows.
   - **Negocio, proyecto y servicios.** Te muestra tus negocios, proyectos y servicios para que elijas, guarda la configuración y confirma que todo está listo.

4. **Prueba.** `/freshbooks-timesheet:draft` redacta la nota de hoy y la abre en la ventana de confirmación; presiona **Later** para probar sin publicar. Para lanzar la ejecución diaria completa ahora mismo:

   ```powershell
   Start-ScheduledTask -TaskName timesheet-automation
   ```

   Aparece la ventana de confirmación; presiona **Later** para probar sin publicar.

Qué saber en Windows:
- Corre solo con tu sesión de Windows iniciada. Si la pantalla está bloqueada, la ventana te espera al desbloquear, hasta `CONFIRM_TIMEOUT`.
- Si la computadora estaba apagada o suspendida a las 17:30, corre al volver. También corre con batería.
- Los avisos aparecen como notificaciones de Windows. Si no los ves, revisa *No molestar* en la configuración de notificaciones.

### Uso diario

De lunes a viernes a las 17:30 aparece la ventana con la nota del día. Puedes editarla y elegir:
- **Publish**: crea las dos entradas en FreshBooks.
- **Later**: el borrador queda pendiente con tus cambios, y la próxima vez la ventana abre tu versión. Si no respondes antes de `CONFIRM_TIMEOUT`, también queda pendiente. Claude Code te recuerda los borradores pendientes.
- **Skip**: ese día no se registra y no vuelve a preguntar.

Si publicaste por error, lo deshaces con `/freshbooks-timesheet:undo FECHA`.

**Edita la nota y el plugin aprende.** Además de editar en la ventana, puedes pedírselo a Claude con `/freshbooks-timesheet:edit [FECHA]`: describes los cambios ("agrega la llamada con el cliente", "más corto") o pegas tu versión, y queda guardada como borrador sin publicarse. Cada vez que publicas una nota con cambios, el plugin guarda la versión que redactó y la que publicaste. Las más recientes se usan como ejemplo en las siguientes notas, así que con el tiempo salen más parecidas a como tú escribes.

Si un día laboral quedó sin registrar (la computadora estaba apagada, o elegiste Later), se ofrece otra vez en la siguiente ejecución, hasta `BACKFILL_DAYS` días después. Si esa ejecución corre antes de las 17:30, por ejemplo al encender la computadora en la mañana, solo ofrece los días anteriores: el de hoy espera a su hora.

Comandos en Claude Code:

| Comando | Qué hace |
|---|---|
| `/freshbooks-timesheet:draft [FECHA]` | Redacta la nota de ese día y la abre en la ventana de confirmación; por defecto, hoy |
| `/freshbooks-timesheet:hours [DESDE] [HASTA]` | Horas por día y días faltantes; por defecto, la semana actual |
| `/freshbooks-timesheet:confirm` | Revisa y confirma los borradores pendientes |
| `/freshbooks-timesheet:edit [FECHA]` | Cambia la nota con tus palabras o las de Claude y la guarda como borrador, sin publicar |
| `/freshbooks-timesheet:undo FECHA` | Borra las entradas que creó el plugin ese día |
| `/freshbooks-timesheet:setup` | Configuración inicial; se puede repetir |
| `/freshbooks-timesheet:login` | Inicia sesión en FreshBooks desde el navegador, o cambia de cuenta |

También funciona en lenguaje natural: "¿cuántas horas llevo esta semana?", "redacta mi timesheet de ayer".

Nada publica sin **Publish**: ni la ejecución diaria, ni los comandos, ni el MCP.

### Personaliza

Todo vive en la carpeta de configuración, fuera del plugin, así que las actualizaciones no lo tocan:

| Sistema | Carpeta de configuración | Log |
|---|---|---|
| macOS | `~/.config/timesheet` | `~/Library/Logs/timesheet.log` |
| Linux | `~/.config/timesheet` | `~/.local/state/timesheet.log` |
| Windows | `%APPDATA%\timesheet` | `%APPDATA%\timesheet\timesheet.log` |

En esa carpeta:
- `style.md`: pon 1 o 2 notas tuyas. Claude sigue su formato y su forma de escribir; de las reglas de `mcp/note_format.md` solo mantiene las secciones, el texto plano (FreshBooks no muestra Markdown), el idioma y lo que nunca debe incluir.
- `holidays.txt`: tus feriados y vacaciones, una fecha por línea.
- `adjustments.jsonl`: tus correcciones a las notas publicadas, de donde aprende el plugin. Bórralo para empezar de cero.
- `config.env`: las opciones de esta tabla.

| Variable | Por defecto | Uso |
|---|---|---|
| `STANDUP_NOTE` | `Daily Standup` | Nota de la entrada del standup |
| `STANDUP_MINUTES` / `GENERAL_MINUTES` | `30` / `450` | Duración de cada entrada, en minutos |
| `DAY_START` | `09:00` | Hora de inicio de las entradas |
| `SCHEDULE_TIME` | `17:30` | Hora de la ejecución diaria; vuelve a ejecutar `/freshbooks-timesheet:setup` después de cambiarla |
| `TIMESHEET_LANG` | `English` | Idioma de la nota |
| `CLAUDE_MODEL` | `sonnet` | Modelo que redacta la nota en la ejecución diaria. `sonnet` usa el Sonnet más nuevo de tu Claude Code; vacío usa tu modelo por defecto |
| `TIMESHEET_JIRA_KEYS` | vacío | Prefijos de tickets que cuentan, por ejemplo `PROJ,OPS` |
| `TIMESHEET_EXCLUDE` | vacío | Carpetas de proyectos personales que se ignoran |
| `BACKFILL_DAYS` | `3` | Días hacia atrás que se revisan |
| `CONFIRM_TIMEOUT` | `1800` | Segundos que espera la ventana de confirmación |
| `TIMESHEET_LEARN` | `true` | Aprender de tus correcciones; `false` para desactivarlo |
| `TIMESHEET_LEARN_EXAMPLES` | `3` | Cuántas correcciones recientes usa como ejemplo |

Para abrir `config.env`: `nano ~/.config/timesheet/config.env` en macOS y Linux, o `notepad "$env:APPDATA\timesheet\config.env"` en Windows.

### Si algo falla

- Pregúntale a Claude "¿está listo el timesheet?". Revisa la instalación y te dice qué falta.
- Revisa el log (ver [Personaliza](#personaliza)). En macOS, launchd además escribe en `~/Library/Logs/timesheet.launchd.log`; en Linux, systemd guarda la salida en `journalctl --user -u timesheet-automation.service`.
- Revisa el estado de la ejecución diaria:

  | Sistema | Comando |
  |---|---|
  | macOS | `launchctl print gui/$(id -u)/com.timesheet-automation` |
  | Linux | `systemctl --user list-timers timesheet-automation.timer` |
  | Windows (PowerShell) | `Get-ScheduledTaskInfo -TaskName timesheet-automation` (`LastTaskResult` 0 = sin error) |

Problemas conocidos:
- **No aparecen los comandos `/freshbooks-timesheet:*`.** Reinicia Claude Code. Con versiones anteriores a la 2.1.275, instala en dos pasos: `/plugin marketplace add josuebass09/timesheet-automation` y luego `/plugin install freshbooks-timesheet@timesheet-automation`. Este repositorio es también el marketplace del plugin.
- **macOS: la ventana no aparece.** En Configuración del Sistema → Privacidad y seguridad → Automatización, revisa que el permiso sobre *System Events* no esté desactivado.
- **Linux: la ventana no aparece y el log dice que el borrador quedó pendiente.** Falta `zenity`, o la ejecución diaria no tiene las variables de tu sesión gráfica. Vuelve a ejecutar `/freshbooks-timesheet:setup` desde una terminal de tu escritorio.
- **Windows: el plugin no arranca.** Revisa que la opción **Python command** sea `py` o `python` en `/config`.

### Desinstalar

1. Quita la ejecución diaria y los datos locales:

   | Sistema | Comandos |
   |---|---|
   | macOS | `launchctl bootout gui/$(id -u)/com.timesheet-automation`<br>`rm ~/Library/LaunchAgents/com.timesheet-automation.plist`<br>`security delete-generic-password -s timesheet-freshbooks`<br>`rm -rf ~/.config/timesheet ~/Library/Logs/timesheet*.log` |
   | Linux | `systemctl --user disable --now timesheet-automation.timer`<br>`rm ~/.config/systemd/user/timesheet-automation.*`<br>`systemctl --user daemon-reload`<br>`rm -rf ~/.config/timesheet ~/.local/state/timesheet.log` |
   | Windows (PowerShell) | `Unregister-ScheduledTask -TaskName timesheet-automation -Confirm:$false`<br>`Remove-Item -Recurse "$env:APPDATA\timesheet"` |

2. En Claude Code: `/plugin uninstall freshbooks-timesheet`.

Si instalaste sin plugin, en el paso 2 ejecuta `claude mcp remove -s user timesheet` y borra el repo clonado. Con el repo clonado también puedes quitar la ejecución diaria con `python3 scripts/setup.py --uninstall`.

### Avanzado

#### Sin plugin (solo MCP)

En vez de instalar el plugin y ejecutar `/freshbooks-timesheet:setup`:

```bash
git clone https://github.com/josuebass09/timesheet-automation.git
python3 timesheet-automation/scripts/setup.py --with-mcp   # en Windows: py timesheet-automation\scripts\setup.py --with-mcp
```

Crea la configuración, instala la ejecución diaria y registra el MCP en Claude Code. En macOS, clona el repo fuera de Documents, Desktop y Downloads: la protección de privacidad del sistema impide que las tareas programadas lean esas carpetas.

Después inicia sesión con `python3 timesheet-automation/mcp/freshbooks.py login` y pídele a Claude que configure el timesheet: te muestra tus negocios, proyectos y servicios y guarda lo que elijas.

El MCP también funciona en Claude Desktop y otros clientes MCP: ver [mcp/README.md](mcp/README.md).

#### Cómo inicia sesión en FreshBooks

FreshBooks solo entrega tokens a apps que presentan un *client secret*, y un plugin que se instala desde un repo público no puede guardarlo. Por eso el inicio de sesión pasa por un relay pequeño en Cloudflare ([worker/](worker/README.md)), que guarda el secret de la app del plugin y no almacena nada. El relay lleva tu navegador a FreshBooks, devuelve el código a tu computadora y le agrega el secret al canjear o renovar el token. Los tokens quedan solo en tu computadora, y un código interceptado no sirve sin el verificador PKCE, que nunca sale de ella.

#### Con tu propia app de FreshBooks

Si prefieres no usar el relay:

1. En https://my.freshbooks.com/#/developer crea una app con *Redirect URI* `https://localhost/callback` y los scopes `user:profile:read`, `user:time_entries:read`, `user:time_entries:write`, `user:projects:read`, `user:billable_items:read` y `user:clients:read`.
2. Después del setup, ejecuta en una terminal:

   ```bash
   python3 "$(cat ~/.config/timesheet/app-root.txt)/mcp/freshbooks.py" auth                    # macOS y Linux
   py "$(Get-Content $env:APPDATA\timesheet\app-root.txt)\mcp\freshbooks.py" auth          # Windows (PowerShell)
   ```

   Pega el *Client ID* y el *Client Secret*, abre la URL que muestra y aprueba el acceso. El navegador falla al abrir `https://localhost/callback`: copia esa URL completa y pégala en la terminal.

Esos tokens se renuevan directamente con FreshBooks, sin pasar por el relay.

#### Desde la terminal

La configuración deja un lanzador fijo, `run.py`, en la carpeta de configuración. Úsalo con tu comando de Python, por ejemplo `python3 ~/.config/timesheet/run.py confirm` en macOS y Linux, o `py "$env:APPDATA\timesheet\run.py" confirm` en Windows.

| Comando | Qué hace |
|---|---|
| `run.py` | Días faltantes y hoy, con confirmación (lo que ejecuta la tarea diaria) |
| `run.py confirm [FECHA]` | Reabre la confirmación de los borradores pendientes |
| `run.py regen FECHA` | Descarta el borrador o el Skip de ese día y genera uno nuevo |
| `run.py draft [FECHA]` | Muestra la nota y el payload, sin publicar |
| `run.py hours [DESDE] [HASTA]` | Horas por día |
| `run.py undo [FECHA]` | Borra las entradas que creó la herramienta ese día |

#### Cómo funciona por dentro

| Pieza | Rol |
|---|---|
| `mcp/` | Servidor MCP, el núcleo: digest de sesiones, cliente de FreshBooks, diálogo de confirmación y programación diaria. Ver [mcp/README.md](mcp/README.md) |
| `skills/` | Los comandos `/freshbooks-timesheet:*` |
| `scripts/setup.py` | Crea la configuración, el lanzador `run.py` y la ejecución diaria |
| `worker/` | Relay de inicio de sesión en Cloudflare. Ver [worker/README.md](worker/README.md) |
| `.claude-plugin/` | Manifiesto del plugin, opción `python_command` y marketplace |

Cada versión del plugin vive en una carpeta distinta, así que la tarea diaria ejecuta `run.py`, que lee en `app-root.txt` dónde está la versión instalada. El servidor MCP actualiza ese archivo cada vez que arranca. La ejecución diaria arma el digest en Python y le pide la nota a `claude -p`; si ese día no hubo sesiones, no llama a Claude.

| Sistema | Ejecución diaria | Ventana de confirmación | Avisos |
|---|---|---|---|
| macOS | Agente de launchd `com.timesheet-automation` | AppleScript (`osascript`) | Centro de notificaciones |
| Linux | Timer de systemd de usuario `timesheet-automation.timer` | `zenity`; sin él, el borrador queda pendiente | `notify-send` |
| Windows | Tarea `timesheet-automation` del Programador de tareas | Windows Forms (PowerShell) | Notificación de Windows |

#### Tests

```bash
python3 -m unittest discover -s mcp/tests && python3 -m unittest discover -s tests
node --test worker/test/*.test.js
claude plugin validate .
```

En cada push, GitHub Actions corre los tests en macOS, Linux y Windows con Python 3.9 y 3.13 ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)). Ahí también corren tests de integración con el sistema real: Keychain, DPAPI, PowerShell, launchd, Programador de tareas, systemd y las ventanas de confirmación. Crean llaveros y tareas programadas, así que en tu computadora solo corren si defines `TIMESHEET_NATIVE_TESTS=1`.

## Licencia

[MIT](LICENSE)

El ícono usa `clock-check` de [Tabler Icons](https://tabler.io/icons) (MIT, © Paweł Kuna; ver [.claude-plugin/icon-LICENSE.txt](.claude-plugin/icon-LICENSE.txt)).

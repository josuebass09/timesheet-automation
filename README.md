# Timesheet for FreshBooks

<img src=".claude-plugin/icon.png" alt="" width="96">

**Timesheet for FreshBooks** (`freshbooks-timesheet`) es un plugin de Claude Code que registra las horas de cada día laboral en FreshBooks sin abrir la web. Nada se publica sin tu confirmación.

Funciona solo en **Claude Code** (terminal, extensiones de IDE o la pestaña Code de la app de escritorio), en **macOS, Linux y Windows**.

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

- Solo Claude Code. En el chat de claude.ai y en Cowork no funciona, porque necesita un servidor MCP local y las sesiones de Claude Code guardadas en tu computadora.
- Requiere acceso a la API de FreshBooks. Algunas cuentas de miembro de equipo no pueden crear apps en el portal de desarrolladores.
- Solo ve el trabajo hecho en Claude Code en esa computadora.

Los pasos 1 a 7 sirven para los tres sistemas. Para ver los comandos exactos de cada uno, sigue [macOS paso a paso](#macos-paso-a-paso), [Linux paso a paso](#linux-paso-a-paso) o [Windows paso a paso](#windows-paso-a-paso).

### 1. Requisitos

- Claude Code con sesión iniciada.
- Python 3.9 o superior. No usa dependencias externas.
- Una cuenta de FreshBooks que pueda crear una app de API.
- En Linux, un escritorio con systemd, `zenity` para el diálogo de confirmación y `notify-send` para los avisos. Sin `zenity`, los borradores quedan pendientes y se confirman con `/freshbooks-timesheet:confirm` o en la terminal.

Para comprobarlo, en una terminal:

| Sistema | Comando | Si falta Python |
|---|---|---|
| macOS | `python3 --version` | `xcode-select --install` |
| Linux | `python3 --version` | El gestor de paquetes de tu distribución; ver [Linux paso a paso](#linux-paso-a-paso) |
| Windows | `py --version` | Instalador de [python.org](https://www.python.org/downloads/) o `winget install Python.Python.3.12` |

### 2. Instala el plugin

En Claude Code:

```
/plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
```

Al activarlo, Claude Code pide la opción **Python command**: deja `python3` en macOS y Linux, y pon `py` (o `python`) en Windows. Se puede cambiar después en `/config`.

Con versiones de Claude Code anteriores a la 2.1.275, hazlo en dos pasos: `/plugin marketplace add josuebass09/timesheet-automation` y luego `/plugin install freshbooks-timesheet@timesheet-automation`. Si después los comandos `/freshbooks-timesheet:*` no aparecen, reinicia Claude Code.

### 3. Ejecuta la configuración guiada

```
/freshbooks-timesheet:setup
```

Te pregunta el nombre de la entrada del standup (por ejemplo "Acme Standup") y luego:
- crea la carpeta de configuración con `config.env`, `style.md` y `holidays.txt`;
- instala la ejecución diaria de lunes a viernes a las 17:30.

| Sistema | Carpeta de configuración | Ejecución diaria |
|---|---|---|
| macOS | `~/.config/timesheet` | Agente de launchd `com.timesheet-automation` |
| Linux | `~/.config/timesheet` | Timer de systemd de usuario `timesheet-automation.timer` |
| Windows | `%APPDATA%\timesheet` | Tarea del Programador de tareas `timesheet-automation` |

Si la computadora estaba dormida a esa hora, la ejecución corre al despertar. Si estaba apagada, en Linux y Windows corre al encenderla; en macOS, ese día se ofrece en la siguiente ejecución. Una ejecución atrasada que corre antes de las 17:30 solo ofrece los días anteriores; el de hoy espera a su hora.

### 4. Crea la app de FreshBooks y autorízala

1. Entra a https://my.freshbooks.com/#/developer y crea una app.
2. Como *Redirect URI* pon `https://localhost/callback`.
3. Activa los scopes `user:profile:read`, `user:time_entries:read`, `user:time_entries:write`, `user:projects:read`, `user:billable_items:read` y `user:clients:read`.
4. En una terminal, ejecuta el comando `auth` que te muestra `/freshbooks-timesheet:setup`. Tiene esta forma:

   ```bash
   python3 <carpeta del plugin>/mcp/freshbooks.py auth
   ```

   En PowerShell lleva `&` al inicio: `& "py" "<carpeta del plugin>\mcp\freshbooks.py" auth`.

5. Pega el *Client ID* y el *Client Secret*.
6. Abre la URL que muestra y aprueba el acceso. El navegador va a fallar al cargar `https://localhost/callback`; es lo esperado.
7. Copia la URL completa de la barra de direcciones y pégala en la terminal.

Los tokens se guardan en el Keychain en macOS (`timesheet-freshbooks`), en un archivo con permisos 600 en Linux y en un archivo cifrado con DPAPI en Windows.

### 5. Elige negocio, proyecto y servicios

Vuelve a Claude Code y dile que ya terminaste la autorización. `/freshbooks-timesheet:setup` ejecuta `discover`, te muestra tus negocios, proyectos y servicios, y guarda en `config.env` los que elijas: el servicio para el standup y el servicio para General. Al final confirma con `timesheet_status` que todo está listo.

### 6. Prueba

1. `/freshbooks-timesheet:draft` muestra la nota de hoy sin publicar nada.
2. Para lanzar la ejecución programada en este momento:

   | Sistema | Comando |
   |---|---|
   | macOS | `launchctl kickstart -k gui/$(id -u)/com.timesheet-automation` |
   | Linux | `systemctl --user start --no-block timesheet-automation.service` |
   | Windows (PowerShell) | `Start-ScheduledTask -TaskName timesheet-automation` |

3. Aparece el diálogo de confirmación. Presiona **Later** para probar sin publicar, o **Publish** para registrar el día de verdad. Si publicaste por error, lo deshaces con `/freshbooks-timesheet:undo FECHA`.

La primera vez, macOS puede pedir permiso para mostrar notificaciones o para que `osascript` controle *System Events*. Acéptalo; sin eso no aparecen el diálogo ni los avisos.

### 7. Personaliza (opcional)

En la carpeta de configuración:
- `style.md`: pon 1 o 2 notas tuyas para que la redacción se parezca a la tuya.
- `holidays.txt`: tus feriados y vacaciones, una fecha por línea.
- `config.env`: duraciones, horarios, idioma y filtros. Ver [Configuración](#configuración).

### macOS paso a paso

Los mismos pasos 1 a 7, con los comandos para macOS. La carpeta de configuración es `~/.config/timesheet`.

1. **Instala Python 3.9 o superior.** El `python3` de las herramientas de línea de comandos de Xcode trae la 3.9 y sirve; también el de Homebrew (`brew install python`).

   ```bash
   xcode-select --install   # solo si python3 no existe
   python3 --version
   claude --version
   ```

2. **Instala el plugin** en Claude Code:

   ```
   /plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
   ```

   Cuando pida **Python command**, deja `python3`.

3. **Ejecuta `/freshbooks-timesheet:setup`.** Crea `~/.config/timesheet` y el agente de launchd `~/Library/LaunchAgents/com.timesheet-automation.plist`, de lunes a viernes a las 17:30. El agente guarda el `PATH` de tu sesión para encontrar `claude`, y también `node` si instalaste Claude Code con npm. Si después cambias de versión de Node o mueves `claude`, vuelve a ejecutar el setup. Para comprobar el agente:

   ```bash
   launchctl print gui/$(id -u)/com.timesheet-automation | grep -E "state|last exit"
   ```

4. **Autoriza FreshBooks.** Crea la app como en el [paso 4](#4-crea-la-app-de-freshbooks-y-autorízala). Luego, en Terminal, ejecuta el comando `auth` que te da el setup:

   ```bash
   "/usr/bin/python3" "/Users/<usuario>/.claude/plugins/cache/.../mcp/freshbooks.py" auth
   ```

   - El *Client Secret* no se ve al pegarlo con Cmd+V; es normal.
   - El navegador falla al abrir `https://localhost/callback`. Copia esa URL completa y pégala en Terminal.
   - Los tokens quedan en tu llavero de inicio de sesión como `timesheet-freshbooks`; puedes verlo en Acceso a Llaveros.

5. **Elige negocio, proyecto y servicios.** Vuelve a Claude Code y dile que terminaste; el setup ejecuta `discover` y guarda tu elección.

6. **Prueba.** `/freshbooks-timesheet:draft` muestra la nota sin publicar. Para lanzar el agente ahora:

   ```bash
   launchctl kickstart -k gui/$(id -u)/com.timesheet-automation
   ```

   Se abre un diálogo con la nota y los botones **Skip**, **Later** y **Publish**. La primera vez, macOS puede pedir permiso para que `osascript` controle *System Events*; acéptalo. Si el diálogo no aparece, revisa los logs:

   ```bash
   tail -n 20 ~/Library/Logs/timesheet.log
   tail -n 20 ~/Library/Logs/timesheet.launchd.log
   ```

7. **Personaliza** `style.md`, `holidays.txt` y `config.env` en `~/.config/timesheet`. Usa un editor de texto plano como `nano`; TextEdit puede cambiar las comillas por comillas tipográficas y romper `config.env`.

   ```bash
   nano ~/.config/timesheet/config.env
   ```

Cómo se comporta en macOS:
- El agente corre solo con tu sesión de macOS iniciada. Si la Mac estaba dormida a las 17:30, corre al despertar. Si estaba apagada, launchd no recupera esa ejecución; el día se ofrece en la siguiente, dentro de `BACKFILL_DAYS`.
- En el diálogo, Return presiona **Publish**. Para un salto de línea dentro de la nota usa Option+Return.
- Los avisos salen con el nombre *Editor de Scripts* (Script Editor). Si no los ves, actívalo en Configuración del Sistema → Notificaciones.

### Linux paso a paso

Los mismos pasos 1 a 7, con los comandos para Linux. Necesita un escritorio (GNOME, KDE, Cinnamon, etc.) con systemd. La carpeta de configuración es `~/.config/timesheet`.

1. **Instala Python 3.9 o superior, `zenity` y `notify-send`:**

   ```bash
   sudo apt install python3 zenity libnotify-bin   # Debian, Ubuntu, Linux Mint
   sudo dnf install python3 zenity libnotify       # Fedora
   sudo pacman -S python zenity libnotify          # Arch
   ```

   Comprueba `python3 --version` y `claude --version`. Ubuntu 20.04 trae Python 3.8, que no sirve.

2. **Instala el plugin** en Claude Code:

   ```
   /plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
   ```

   Cuando pida **Python command**, deja `python3`.

3. **Ejecuta `/freshbooks-timesheet:setup`** con Claude Code abierto en una terminal de tu escritorio, no por SSH. El setup copia al timer las variables de tu sesión gráfica (`DISPLAY`, `WAYLAND_DISPLAY`, etc.), y sin ellas el diálogo no puede abrirse. Crea `~/.config/timesheet` y el timer de systemd de usuario `timesheet-automation.timer`, de lunes a viernes a las 17:30. Si el setup muestra avisos `•` sobre `zenity`, `notify-send` o la sesión gráfica, resuélvelos y vuelve a ejecutarlo. Para comprobar el timer:

   ```bash
   systemctl --user list-timers timesheet-automation.timer
   ```

4. **Autoriza FreshBooks.** Crea la app como en el [paso 4](#4-crea-la-app-de-freshbooks-y-autorízala). Luego, en una terminal, ejecuta el comando `auth` que te da el setup:

   ```bash
   "/usr/bin/python3" "/home/<usuario>/.claude/plugins/cache/.../mcp/freshbooks.py" auth
   ```

   - El *Client Secret* no se ve al pegarlo (Ctrl+Shift+V en la mayoría de las terminales); es normal.
   - El navegador falla al abrir `https://localhost/callback`. Copia esa URL completa y pégala en la terminal.
   - Los tokens quedan en `~/.config/timesheet/tokens.json`, con permisos 600. No están cifrados: los protege tu usuario de Linux, así que conviene tener el disco cifrado.

5. **Elige negocio, proyecto y servicios.** Vuelve a Claude Code y dile que terminaste; el setup ejecuta `discover` y guarda tu elección.

6. **Prueba.** `/freshbooks-timesheet:draft` muestra la nota sin publicar. Para lanzar el timer ahora:

   ```bash
   systemctl --user start --no-block timesheet-automation.service
   ```

   Se abre una ventana de `zenity` con la nota y los botones **Publish**, **Later** y **Skip**. Si no aparece, revisa el log:

   ```bash
   tail -n 20 ~/.local/state/timesheet.log
   journalctl --user -u timesheet-automation.service -n 20
   ```

7. **Personaliza** `style.md`, `holidays.txt` y `config.env` en `~/.config/timesheet`:

   ```bash
   nano ~/.config/timesheet/config.env
   ```

Cómo se comporta en Linux:
- El timer de usuario corre mientras tu sesión está abierta. Si la computadora estaba apagada o suspendida a las 17:30, corre en cuanto vuelves a iniciar sesión.
- Sin `zenity` o sin escritorio, la ejecución no puede preguntar y deja el borrador pendiente. Claude Code te lo recuerda; confírmalo con `/freshbooks-timesheet:confirm` o con `python3 ~/.config/timesheet/run.py confirm` en la terminal.
- Si cambias de escritorio, o de X11 a Wayland, vuelve a ejecutar `/freshbooks-timesheet:setup` para actualizar las variables de sesión del timer.
- Sin systemd (algunas distribuciones, contenedores o WSL sin systemd activado), el setup no instala el timer y muestra una línea para cron en su lugar. Desde cron no se abre el diálogo, así que los borradores se confirman con `/freshbooks-timesheet:confirm`.

### Windows paso a paso

Los mismos pasos 1 a 7, con los comandos para **PowerShell**. La carpeta de configuración es `%APPDATA%\timesheet` (`C:\Users\<usuario>\AppData\Roaming\timesheet`).

La versión para Windows todavía no se ha probado en una computadora real. Si algo falla, abre un [issue](https://github.com/josuebass09/timesheet-automation/issues) con el log.

1. **Instala Python 3.9 o superior** desde [python.org](https://www.python.org/downloads/) (deja marcado *py launcher*) o con:

   ```powershell
   winget install Python.Python.3.12
   ```

   Abre una ventana nueva de PowerShell y comprueba `py --version` y `claude --version`. Evita el Python de Microsoft Store: redirige lo que escribe en `%APPDATA%` a otra carpeta.

2. **Instala el plugin** en Claude Code:

   ```
   /plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
   ```

   Cuando pida **Python command**, escribe `py`. Si lo dejaste en `python3`, cámbialo en `/config` (Timesheet for FreshBooks → Python command) y reinicia Claude Code.

3. **Ejecuta `/freshbooks-timesheet:setup`.** Crea `%APPDATA%\timesheet` y la tarea `timesheet-automation` en el Programador de tareas, de lunes a viernes a las 17:30. Para comprobar la tarea:

   ```powershell
   Get-ScheduledTask -TaskName timesheet-automation
   ```

4. **Autoriza FreshBooks.** Crea la app como en el [paso 4](#4-crea-la-app-de-freshbooks-y-autorízala). Luego, en PowerShell, ejecuta el comando `auth` que te da el setup. Empieza con `&`, que PowerShell necesita para ejecutar una ruta entre comillas:

   ```powershell
   & "py" "C:\Users\<usuario>\.claude\plugins\cache\...\mcp\freshbooks.py" auth
   ```

   - El *Client Secret* no se ve al pegarlo (clic derecho o Ctrl+V); es normal.
   - El navegador falla al abrir `https://localhost/callback`. Copia esa URL completa y pégala en PowerShell.
   - Los tokens quedan en `%APPDATA%\timesheet\tokens.dpapi`, cifrados con DPAPI para tu usuario de Windows.

5. **Elige negocio, proyecto y servicios.** Vuelve a Claude Code y dile que terminaste; el setup ejecuta `discover` y guarda tu elección.

6. **Prueba.** `/freshbooks-timesheet:draft` muestra la nota sin publicar. Para lanzar la tarea ahora:

   ```powershell
   Start-ScheduledTask -TaskName timesheet-automation
   ```

   Se abre una ventana con la nota y los botones **Publish**, **Later** y **Skip**. Si no aparece, revisa el log:

   ```powershell
   Get-Content "$env:APPDATA\timesheet\timesheet.log" -Tail 20
   Get-ScheduledTaskInfo -TaskName timesheet-automation   # LastTaskResult 0 = sin error
   ```

7. **Personaliza** `style.md`, `holidays.txt` y `config.env` en `%APPDATA%\timesheet`:

   ```powershell
   notepad "$env:APPDATA\timesheet\config.env"
   ```

Cómo se comporta en Windows:
- La tarea corre solo con tu sesión de Windows iniciada, porque la ventana de confirmación necesita tu escritorio. Si la pantalla está bloqueada, la ventana te espera al desbloquear, hasta `CONFIRM_TIMEOUT`.
- Si la computadora estaba apagada o suspendida a las 17:30, corre al volver. También corre con batería.
- Los avisos aparecen como notificaciones de Windows. Si no los ves, revisa *No molestar* en la configuración de notificaciones.

### Uso diario

De lunes a viernes a las 17:30 aparece un diálogo con la nota del día, que puedes editar:
- **Publish**: crea las dos entradas en FreshBooks.
- **Later**: el borrador queda pendiente. Pasa lo mismo si no respondes antes de `CONFIRM_TIMEOUT`.
- **Skip**: ese día no se registra y no vuelve a preguntar.

Los días laborales sin registrar de los últimos `BACKFILL_DAYS` días se ofrecen en la siguiente ejecución. Si esa ejecución corre antes de `SCHEDULE_TIME` (por ejemplo al encender la computadora en la mañana), solo ofrece los días anteriores; el de hoy espera a su hora. Claude Code sabe qué borradores están pendientes y te los recuerda.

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

Todo vive en la carpeta de configuración, fuera del plugin, así que las actualizaciones no lo tocan.

| Variable (`config.env`) | Por defecto | Uso |
|---|---|---|
| `STANDUP_NOTE` | `Daily Standup` | Nota de la entrada del standup |
| `STANDUP_MINUTES` / `GENERAL_MINUTES` | `30` / `450` | Duración de cada entrada |
| `DAY_START` | `09:00` | Hora de inicio de las entradas |
| `SCHEDULE_TIME` | `17:30` | Hora de la ejecución diaria; vuelve a correr `/freshbooks-timesheet:setup` después de cambiarla |
| `TIMESHEET_LANG` | `English` | Idioma de la nota |
| `TIMESHEET_JIRA_KEYS` | vacío | Prefijos de tickets que cuentan, por ejemplo `PROJ,OPS` |
| `TIMESHEET_EXCLUDE` | vacío | Carpetas de proyectos personales que se ignoran |
| `BACKFILL_DAYS` | `3` | Días hacia atrás que se revisan |
| `CONFIRM_TIMEOUT` | `1800` | Segundos que espera el diálogo |

Otros archivos:
- `style.md`: notas de ejemplo que imita la redacción. Las reglas están en `mcp/note_format.md`.
- `holidays.txt`: feriados y vacaciones, una fecha por línea.
- Logs: `~/Library/Logs/timesheet.log` en macOS, `~/.local/state/timesheet.log` en Linux y `%APPDATA%\timesheet\timesheet.log` en Windows.

### Alternativa: sin plugin (solo MCP)

Reemplaza los pasos 2 y 3:

```bash
git clone https://github.com/josuebass09/timesheet-automation.git
python3 timesheet-automation/scripts/setup.py --with-mcp   # en Windows: py timesheet-automation\scripts\setup.py --with-mcp
```

Crea la configuración, instala la ejecución diaria y registra el MCP en Claude Code. En macOS, clona el repo fuera de Documents, Desktop y Downloads: la protección de privacidad del sistema impide que las tareas programadas lean esas carpetas.

Después sigue los pasos 4 y 5. Sin el plugin no existe `/freshbooks-timesheet:setup`, así que en el paso 5 ejecuta `python3 timesheet-automation/mcp/freshbooks.py discover` y completa los `FB_*` de `config.env` a mano.

El MCP también funciona en Claude Desktop y otros clientes MCP: ver [mcp/README.md](mcp/README.md).

### Terminal

La configuración deja un lanzador fijo, `run.py`, en la carpeta de configuración. Úsalo con tu comando de Python, por ejemplo `python3 ~/.config/timesheet/run.py confirm` en macOS y Linux, o `py "$env:APPDATA\timesheet\run.py" confirm` en Windows (PowerShell).

| Comando | Qué hace |
|---|---|
| `run.py` | Hoy y días faltantes, con confirmación (lo que ejecuta la tarea diaria) |
| `run.py confirm [FECHA]` | Reabre la confirmación de los borradores pendientes |
| `run.py regen FECHA` | Descarta el borrador o el Skip de ese día y genera uno nuevo |
| `run.py draft [FECHA]` | Muestra la nota y el payload, sin publicar |
| `run.py hours [DESDE] [HASTA]` | Horas por día |
| `run.py undo [FECHA]` | Borra las entradas que creó la herramienta ese día |

### Cómo funciona

| Pieza | Rol |
|---|---|
| `mcp/` | Servidor MCP, el núcleo: digest de sesiones, cliente de FreshBooks, diálogo de confirmación y programación diaria. Ver [mcp/README.md](mcp/README.md) |
| `skills/` | Los comandos `/freshbooks-timesheet:*` |
| `scripts/setup.py` | Crea la configuración, el lanzador `run.py` y la ejecución diaria |
| `.claude-plugin/` | Manifiesto del plugin, opción `python_command` y marketplace |

Cada versión del plugin vive en una carpeta distinta, así que la tarea diaria ejecuta `run.py`, que lee en `app-root.txt` dónde está la versión instalada. El servidor MCP actualiza ese archivo cada vez que arranca. La ejecución diaria arma el digest en Python y le pide la nota a `claude -p`; si ese día no hubo sesiones, no llama a Claude.

| Sistema | Diálogo de confirmación | Avisos |
|---|---|---|
| macOS | AppleScript (`osascript`) | Centro de notificaciones |
| Linux | `zenity`; sin él, el borrador queda pendiente para `/freshbooks-timesheet:confirm` o la terminal | `notify-send` |
| Windows | Ventana de Windows Forms (PowerShell) | Globo de notificación |

### Tests

```bash
python3 -m unittest discover -s mcp/tests && python3 -m unittest discover -s tests
claude plugin validate .
```

### Si algo falla

- Logs: ver [Configuración](#configuración). En macOS, launchd además escribe en `~/Library/Logs/timesheet.launchd.log`; en Linux, systemd guarda la salida en `journalctl --user -u timesheet-automation.service`.
- Estado de la configuración: pregúntale a Claude "¿está listo el timesheet?"; usa `timesheet_status` y te dice qué falta.
- Estado de la ejecución diaria:

  | Sistema | Comando |
  |---|---|
  | macOS | `launchctl print gui/$(id -u)/com.timesheet-automation` |
  | Linux | `systemctl --user list-timers timesheet-automation.timer` |
  | Windows (PowerShell) | `Get-ScheduledTaskInfo -TaskName timesheet-automation` |

- Si en macOS el diálogo no aparece, revisa en Configuración del Sistema → Privacidad y seguridad → Automatización que el permiso sobre *System Events* no esté desactivado.
- Si el MCP no arranca en Windows, revisa que la opción **Python command** sea `py` o `python` en `/config`.
- Si en Linux el diálogo no aparece pero el log dice que el borrador quedó pendiente, falta `zenity` o el timer no tiene las variables de tu sesión gráfica: vuelve a ejecutar `/freshbooks-timesheet:setup` desde una terminal de tu escritorio.

### Desinstalar

1. Quita la ejecución diaria y los datos locales:

   | Sistema | Comandos |
   |---|---|
   | macOS | `launchctl bootout gui/$(id -u)/com.timesheet-automation`<br>`rm ~/Library/LaunchAgents/com.timesheet-automation.plist`<br>`security delete-generic-password -s timesheet-freshbooks`<br>`rm -rf ~/.config/timesheet ~/Library/Logs/timesheet*.log` |
   | Linux | `systemctl --user disable --now timesheet-automation.timer`<br>`rm ~/.config/systemd/user/timesheet-automation.*`<br>`systemctl --user daemon-reload`<br>`rm -rf ~/.config/timesheet ~/.local/state/timesheet.log` |
   | Windows (PowerShell) | `Unregister-ScheduledTask -TaskName timesheet-automation -Confirm:$false`<br>`Remove-Item -Recurse "$env:APPDATA\timesheet"` |

2. En Claude Code: `/plugin uninstall freshbooks-timesheet`. Si instalaste sin plugin, en su lugar: `claude mcp remove -s user timesheet` y borra el repo clonado. Con el repo clonado también puedes quitar la ejecución diaria con `python3 scripts/setup.py --uninstall`.

## Licencia

[MIT](LICENSE)

El ícono usa `clock-check` de [Tabler Icons](https://tabler.io/icons) (MIT, © Paweł Kuna; ver [.claude-plugin/icon-LICENSE.txt](.claude-plugin/icon-LICENSE.txt)).

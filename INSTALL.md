# Guía de instalación

Esta guía te lleva de cero a tu primera nota en FreshBooks con el plugin **Timesheet for FreshBooks** (`freshbooks-timesheet`). Toma unos 10 minutos y sirve para macOS, Linux y Windows.

Al terminar tendrás:
- Una ejecución diaria, de lunes a viernes a las 17:30, que redacta la nota del día a partir de tus sesiones de Claude Code.
- Una ventana donde revisas y editas la nota antes de publicarla. Nada llega a FreshBooks sin que presiones **Publish**.
- Los comandos `/freshbooks-timesheet:*` en Claude Code, para redactar cualquier día, ver tus horas o deshacer una publicación.

Contenido:
1. [Antes de empezar](#1-antes-de-empezar)
2. [Prepara tu sistema](#2-prepara-tu-sistema)
3. [Instala el plugin](#3-instala-el-plugin)
4. [Configura el plugin](#4-configura-el-plugin)
5. [Prueba](#5-prueba)
6. [Ajusta el estilo de tus notas](#6-ajusta-el-estilo-de-tus-notas-opcional)
7. [Actualiza el plugin](#7-actualiza-el-plugin)
8. [Problemas comunes](#8-problemas-comunes)

## 1. Antes de empezar

Necesitas:

| Requisito | Detalle |
|---|---|
| Claude Code | Con sesión iniciada, en la computadora donde trabajas: terminal, extensión de IDE o la pestaña Code de la app de escritorio. Se recomienda la versión 2.1.275 o superior (`claude update`). No funciona en el chat de claude.ai ni en Cowork. |
| Python | 3.9 o superior. El plugin no instala dependencias externas. |
| FreshBooks | Una cuenta con acceso al proyecto donde registras tus horas. No necesitas crear nada en FreshBooks. |
| Escritorio | La ventana de confirmación necesita una sesión gráfica. En Linux, además, `zenity` y systemd. |

Ten a mano estos datos de FreshBooks; el setup te pide elegirlos de una lista:
- El **negocio** y el **proyecto** donde registras horas.
- El **servicio** de la reunión diaria, por ejemplo *Meetings*.
- El **servicio** del trabajo del día, por ejemplo *General*.
- El nombre que quieres para la entrada del standup, por ejemplo *Acme Standup*.

Si no sabes cuáles usar, pregúntale a quien administra FreshBooks en tu equipo.

**Qué datos usa.** El plugin lee las sesiones de Claude Code que están en tu computadora. Con ellas arma un resumen (proyectos, ramas, tickets, PRs y tus mensajes recortados) y se lo pasa a Claude para que escriba la nota. Esa llamada usa Sonnet y consume de tu plan de Claude, unos pocos miles de tokens por día. El inicio de sesión en FreshBooks pasa por un relay en Cloudflare que no guarda nada, y tus tokens de FreshBooks se quedan en tu computadora.

## 2. Prepara tu sistema

### macOS

En Terminal:

```bash
python3 --version   # 3.9 o superior
claude --version
```

Si `python3` no existe, instálalo con `xcode-select --install` (trae la 3.9) o con `brew install python`.

### Linux

Instala Python, `zenity` (la ventana de confirmación) y `notify-send` (los avisos):

```bash
sudo apt install python3 zenity libnotify-bin   # Debian, Ubuntu, Linux Mint
sudo dnf install python3 zenity libnotify       # Fedora
sudo pacman -S python zenity libnotify          # Arch
```

Comprueba `python3 --version` y `claude --version`. Ubuntu 20.04 trae Python 3.8, que no sirve.

### Windows

Los comandos son para **PowerShell**. La versión para Windows todavía no se ha probado en una computadora real; si algo falla, abre un [issue](https://github.com/josuebass09/timesheet-automation/issues) con el log.

Instala Python 3.9 o superior desde [python.org](https://www.python.org/downloads/), dejando marcado *py launcher*, o con:

```powershell
winget install Python.Python.3.12
```

Abre una ventana nueva de PowerShell y comprueba `py --version` y `claude --version`. Evita el Python de Microsoft Store: guarda lo que escribe en `%APPDATA%` en otra carpeta.

## 3. Instala el plugin

En Claude Code:

```
/plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
```

Cuando te pida **Python command**, deja `python3` en macOS y Linux, o escribe `py` en Windows.

Si tu Claude Code es anterior a la 2.1.275, instala en dos pasos:

```
/plugin marketplace add josuebass09/timesheet-automation
/plugin install freshbooks-timesheet@timesheet-automation
```

Reinicia Claude Code. Al escribir `/freshbooks-timesheet:` deberías ver los comandos del plugin.

## 4. Configura el plugin

En Claude Code:

```
/freshbooks-timesheet:setup
```

En Linux, ejecútalo desde una terminal de tu escritorio, no por SSH: la ejecución diaria guarda las variables de tu sesión gráfica para poder abrir la ventana.

El setup te lleva por tres partes. Puedes repetirlo cuando quieras; lo que ya está listo se salta.

**Configuración local.** Te pregunta el nombre de la entrada del standup. Después crea la carpeta de configuración e instala la ejecución diaria:

| Sistema | Carpeta de configuración | Ejecución diaria |
|---|---|---|
| macOS | `~/.config/timesheet` | Agente de launchd `com.timesheet-automation` |
| Linux | `~/.config/timesheet` | Timer de systemd de usuario `timesheet-automation.timer` |
| Windows | `%APPDATA%\timesheet` | Tarea `timesheet-automation` del Programador de tareas |

Si muestra avisos (líneas con ✗ o •), Claude te explica cómo resolverlos.

**Inicio de sesión en FreshBooks.** Se abre FreshBooks en tu navegador. Inicia sesión con tu cuenta y presiona **Allow**. Si no se abre ninguna pestaña, Claude te muestra el enlace. Nunca escribas tu contraseña ni códigos en el chat. Los tokens quedan solo en tu computadora:

| Sistema | Dónde quedan los tokens |
|---|---|
| macOS | Llavero, como `timesheet-freshbooks` |
| Linux | `~/.config/timesheet/tokens.json`, con permisos 600. No están cifrados, así que conviene tener el disco cifrado. |
| Windows | `%APPDATA%\timesheet\tokens.dpapi`, cifrados con DPAPI para tu usuario |

**Negocio, proyecto y servicios.** Claude te muestra tus negocios, proyectos y servicios de FreshBooks. Elige el proyecto, el servicio del standup y el del trabajo del día. El plugin comprueba que existan en tu cuenta y los guarda.

Al final, Claude confirma que todo está listo. Si quieres comprobarlo después, pregúntale "¿está listo el timesheet?".

## 5. Prueba

En Claude Code:

```
/freshbooks-timesheet:draft
```

Claude redacta la nota de hoy y la abre en una ventana del sistema. Para probar sin publicar, presiona **Later**. Los botones son:
- **Publish**: crea las dos entradas en FreshBooks, el standup (30 min) y el trabajo del día (7.5 h).
- **Later**: guarda el borrador, con tus cambios, sin publicar. Lo retomas con `/freshbooks-timesheet:confirm`.
- **Skip**: ese día no se registra.

Para otro día, agrega la fecha: `/freshbooks-timesheet:draft 2026-12-04`. Si ese día no tiene sesiones de Claude Code en esta computadora, no abre ninguna ventana.

Para probar también la ejecución diaria ahora mismo:

| Sistema | Comando |
|---|---|
| macOS | `launchctl kickstart -k gui/$(id -u)/com.timesheet-automation` |
| Linux | `systemctl --user start --no-block timesheet-automation.service` |
| Windows (PowerShell) | `Start-ScheduledTask -TaskName timesheet-automation` |

La primera vez en macOS, el sistema puede pedir permiso para que `osascript` controle *System Events*: acéptalo, o la ventana no aparece.

Si publicaste por error, `/freshbooks-timesheet:undo FECHA` borra las entradas que creó el plugin ese día.

## 6. Ajusta el estilo de tus notas (opcional)

En la carpeta de configuración:
- **`style.md`**: pega una o dos notas tuyas. Claude copia su formato, sus secciones y su forma de escribir, nunca su contenido.
- **`holidays.txt`**: tus feriados y vacaciones, una fecha por línea (`2026-12-25`). Esos días no se registran.
- **`config.env`**: horarios, duraciones, idioma de la nota y otras opciones. La lista completa está en el [README](README.md#personaliza).

Ábrelos con `nano` en macOS y Linux (por ejemplo `nano ~/.config/timesheet/style.md`), o con `notepad` en Windows. En macOS evita TextEdit: puede cambiar las comillas y romper el archivo.

Además, cada vez que publicas una nota con cambios, el plugin guarda tu versión y la usa como ejemplo en las siguientes.

## 7. Actualiza el plugin

En Claude Code:

1. Descarga la lista nueva del marketplace:

   ```
   /plugin marketplace update timesheet-automation
   ```

2. Abre `/plugin`, busca **freshbooks-timesheet** entre los instalados y actualízalo.
3. Reinicia Claude Code.

Tu configuración, tus borradores y tu sesión de FreshBooks no se tocan: viven en la carpeta de configuración, fuera del plugin. La ejecución diaria usa la versión nueva sola.

## 8. Problemas comunes

**No aparecen los comandos `/freshbooks-timesheet:*`.** Reinicia Claude Code. Si siguen sin aparecer, instala en dos pasos (ver [paso 3](#3-instala-el-plugin)).

**El plugin no arranca o dice que no encuentra Python.** La opción **Python command** no coincide con tu sistema. Cámbiala en `/config` (Timesheet for FreshBooks → Python command): `python3` en macOS y Linux, `py` o `python` en Windows. Después reinicia Claude Code.

**No se abre el navegador para iniciar sesión.** Abre el enlace que muestra Claude. Para cambiar de cuenta de FreshBooks, usa `/freshbooks-timesheet:login`.

**FreshBooks da error al presionar Allow, o no aparece tu negocio o proyecto.** Revisa que iniciaste sesión con la cuenta que tiene acceso al proyecto. Con cuentas de dueño está probado; con cuentas de miembro de equipo todavía no se ha confirmado. Si falla con una de ellas, abre un [issue](https://github.com/josuebass09/timesheet-automation/issues) con el mensaje de error.

**La ventana no aparece.**
- macOS: en Configuración del Sistema → Privacidad y seguridad → Automatización, revisa que el permiso sobre *System Events* esté activado.
- Linux: falta `zenity`, o configuraste por SSH. Vuelve a ejecutar `/freshbooks-timesheet:setup` desde una terminal de tu escritorio. Mientras tanto, confirma los borradores con `/freshbooks-timesheet:confirm`.
- Windows: si la pantalla está bloqueada, la ventana espera a que la desbloquees.

**"No work found" para un día.** Ese día no hubo sesiones de Claude Code en esta computadora. El plugin solo ve el trabajo hecho en Claude Code en la misma máquina.

**La nota sale con otro formato.** Pega una o dos notas tuyas en `style.md` (ver [paso 6](#6-ajusta-el-estilo-de-tus-notas-opcional)). Si tu Claude Code es antiguo, actualízalo con `claude update`: el plugin usa el Sonnet más nuevo que tenga tu versión.

Más ayuda, como logs, estado de la ejecución diaria y cómo desinstalar, en el [README](README.md#si-algo-falla).

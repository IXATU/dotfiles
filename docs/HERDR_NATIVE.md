# Herdr Native - cockpit de ingeniería IXATU

App Windows 0.1.20 y Core 0.1.23 en Windows y WSL, probados en PC-IXATU-08. El TUI anterior (`herdr`, `ixatu-day`) es un runtime independiente: conservarlo solo como fallback explícito. No ejecutar ambos cockpits por defecto. Las tareas diarias anteriores se pueden ejecutar manualmente en Tools; no arrancamos tareas ni DC al crear spaces. No hay un servidor, túnel o MCP nuevo. El conjunto nativo de spaces de la máquina `wsl` constituye el cockpit engineering; App/Core no reutiliza la sesión TUI `ixatu`.

## Instalación inicial (opt-in)

1. En WSL, `cd ~/dotfiles; make install-herdr-native` y, tras revisar, `make install-herdr-native APPLY=1`. No requiere sudo. Se conserva Core 0.1.23; versiones distintas requieren revisión.
2. En Windows, comprobar la política de ejecución corporativa. El script versionado `scripts/install-herdr-native.ps1` admite `-Apply -Register -Distro Ubuntu` (sin parámetros: preview; `-Register`: también inspecciona el registro). Ejecútalo bajo la política vigente, sin modificarla. Si no permite scripts, el operador puede usar el procedimiento oficial aprobado: `irm https://releases.herdr.dev/app/install.ps1 | iex` en PowerShell; comprobar App y Core y registrar una sola vez si falta: `hc machine add --via 'wsl.exe -d Ubuntu -e sh -c' --name wsl`. Verifica `hc machine ls` y `hc exec --on wsl 'hostname; hc --version'`. El instalador oficial revisa checksums; no equivalen a una firma independiente. No actualizar automáticamente a versiones no validadas.
3. Abrir Herdr App desde Inicio. En WSL, ejecutar `python3 scripts/herdr-native.py --configure` y, tras revisar, añadir `--apply`. Conserva los spaces existentes y crea únicamente los ausentes; fusiona `telemetry=false` sin sustituir el resto de settings. `--app` y `--app-home` permiten rutas explícitas. Revisar la distribución y los nombres en `config/herdr/native-spaces.json`. Cerrar/reabrir la App no detiene los agentes del Core.
4. Capacity usa cuatro fuentes MIT fijadas en `config/herdr/capacity/sources.json` y parches/layout derivados del WSK Apache-2.0 `3a5482b6c6b24af9cec2d037890104513c704e91` (licencias conservadas). Son código de confianza, no sandboxed: Git Graph observacional, CI/Pipelines via `gh` con la identidad WSL existente, Monitor procfs. No introducir credenciales nuevas. No instalar mods de licencia no verificada.

```bash
# WSL: usar la ruta real de App Home; ejemplo para la torre.
APP_HOME=/mnt/c/Users/IXATU-08/.config/herdr-app
# Preview obtiene los commits fijados en un directorio temporal.
python3 scripts/herdr-capacity.py --app-home "$APP_HOME" --quota
# Cerrar solo la App antes de aplicar; Core y agentes pueden seguir activos.
mkdir -p -m 700 ~/.local/state/ixatu-herdr
python3 scripts/herdr-capacity.py --app-home "$APP_HOME" --quota --apply \
  --backup "$HOME/.local/state/ixatu-herdr/capacity-$(date +%Y%m%d-%H%M%S)"
```

Abrir Herdr, elegir Capacity desde la paleta. Validar `herdr-app status` y `herdr-app ls` desde Windows. `--sources` permite reutilizar clones locales fijados. El perfil no copia settings, claves, sesiones ni datos privados. El backup privado contiene los bytes anteriores y un manifiesto de hashes/archivos nuevos: para restaurar, cerrar App, revisar hashes del estado instalado, restaurar solo esos archivos o eliminar solo los nuevos del manifiesto; no tocar otras preferencias ni Core. Guardar backups fuera de Git. Repetir el mismo apply no duplica assets. `DRY_RUN=1` fuerza preview.

## Vistas opcionales

`--views` añade Metro, Omarchy y Over9k mediante sus fuentes fijadas en `sources.json`, junto con Capacity. Las tres son adaptaciones visuales: conservan los spaces y el Core; usan controles nativos, la barra local de cuota y componentes seleccionados de cada layout. No se instalan recolectores de credenciales, wallpapers, extensiones, hooks, actualizadores ni automatizaciones de terceros. Los menús especializados no incluidos se sustituyen por controles nativos o la paleta. Over9k no se inyecta en otras vistas. Para cambiar, usar Ctrl+Shift+L o la paleta de Herdr. Capacity sigue siendo la vista principal. Para reproducir las vistas, añadir `--views` al preview y al apply del perfil.

## Cuotas y agentes

`--quota` habilita la barra segmentada (Codex, Cursor y Claude). Codex lee de forma acotada los eventos locales `token_count/rate_limits`. Claude Pro/Max/Ultra puede proporcionar las ventanas de 5 horas y 7 días mediante su [statusLine oficial](https://code.claude.com/docs/en/statusline). Tras aplicar el perfil con `--quota`, ejecutar desde WSL:

```bash
# APP_HOME: mismo directorio Windows usado al instalar Capacity.
python3 "$APP_HOME/mods/ixatu-quota/collect.py" --configure-claude
python3 "$APP_HOME/mods/ixatu-quota/collect.py" --configure-claude --apply
```

La configuración es explícita e idempotente, no sustituye un statusLine personalizado. Guardar una copia privada de `~/.claude/settings.json` antes del apply. Al abrir una sesión interactiva y recibir una respuesta, Claude entrega el JSON al statusLine. Solo se guardan porcentaje usado, renovación y timestamp en `~/.cache/ixatu-herdr/claude-quota.json` (modo 0600); no se guardan prompts, identificadores, credenciales ni la entrada original. Ambas ventanas pueden aparecer de forma independiente. Para Codex y Claude, tras 15 minutos sin nuevos datos se conserva el último porcentaje observado (etiqueta `last`, color atenuado) hasta el vencimiento de cada ventana. Tras el vencimiento se mantiene el marcador sin porcentaje y se solicita refresco; nunca se presupone que la cuota ha vuelto al 100 %. Iniciar una sesión normal para actualizar la lectura. Después de cambiar de cuenta de Claude, eliminar ese snapshot local para evitar mostrar datos anteriores. Si no se reporta cuota (por ejemplo, en Team), mostrar estado de conexión sin inventar porcentajes. Para desactivar la integración, retirar solo el campo statusLine gestionado de los ajustes de Claude y el snapshot local; no restaurar otros ajustes sobre cambios posteriores.

Cursor obtiene el porcentaje `Included` de la vista oficial interactiva `/usage` de Cursor Agent. Validado con CLI `2026.12.02-8b70b6c` y plan Team mensual; solo se muestran ciclos y fechas explícitamente reportados (no se infiere la hora de renovación). Se usa un PTY local acotado (16 s, 64 KiB), en modo `ask`, sin enviar prompts al modelo: solo se confirma `/usage` cuando aparece en el menú oficial. El recolector usa `--trust` exclusivamente sobre su directorio dedicado `~/.cache/ixatu-herdr/cursor-usage-workspace`, privado, vacío y sin symlinks. No se confía en repositorios de trabajo ni se inicia un agente implementador. La CLI podría mantener esa confianza local; no reutilizar ese directorio para otro fin.

La consulta se realiza como máximo cada 10 minutos (también se limita el reintento tras error); la caché privada `~/.cache/ixatu-herdr/cursor-quota.json` se invalida si cambia la cuenta/equipo detectada mediante el comando oficial `status`. Solo guarda una huella de ámbito, timestamps y el porcentaje/ciclo/fecha de renovación; no conserva salida de terminal ni datos de autenticación. Tras 15 minutos o al cruzar el día de renovación, los datos antiguos se marcan stale. Si cambia el formato de la CLI o no se reporta `Included`, se muestra el estado de conexión sin inventar cuota. Consultar el [dashboard de Cursor](https://cursor.com/dashboard) para el detalle de Auto/API y On-Demand. Refresco manual, en WSL:

```bash
python3 "$APP_HOME/mods/ixatu-quota/collect.py" --refresh-cursor
```

No se consultan APIs privadas de cuotas ni se leen almacenes de credenciales. Sin `--quota`, el indicador se muestra deshabilitado.

Las implementaciones nuevas se lanzan con DevX v0.6.0 o posterior:

```bash
uv run --project ~/projects/devx --locked devx agents launch \
  codex /ruta/absoluta/al/worktree --name 'Codex #issue' --prompt 'Encargo'
```

Un space por proyecto, una pestaña por tarea, un escritor por worktree. No hay un máximo fijo de agentes locales: antes de lanzar otro implementador, revisar cuotas CPU/RAM (Capacity y carga del host) y coordinar con el operador. Comprobar la ubicación, el proceso y el estado Core (`hc get`, `reported`/`status`; no confundir el nombre de pestaña con éxito). Limpiar únicamente la pestaña propia tras completar el trabajo. No abrir Cursor IDE salvo petición expresa. Fallback sin visibilidad solo con aprobación explícita. Ver [DevX native launch](https://github.com/IXATU/devx/blob/main/docs/runbooks/herdr-native-launch.md).

### Cursor → Core (OSC 7501, opt-in)

El CLI de Cursor no emite OSC 7501 de forma nativa; Herdr Core solo lista agentes que lo reportan ([herdr-app#98](https://github.com/herdrdev/herdr-app/issues/98)). La integración TUI `herdr integration install cursor` (`~/.cursor/herdr-agent-state.sh`) sigue sirviendo al terminal Herdr clásico y **no** sustituye esto.

Instalación versionada, preview por defecto (no toca Codex/Claude ni las cuotas de Capacity):

```bash
cd ~/dotfiles
make install-herdr-cursor-status
make install-herdr-cursor-status APPLY=1
# opcional: BACKUP=… explícito; si se omite, apply guarda copia en ~/.local/state/ixatu-herdr/cursor-status-<ts>/
```

Copia `config/herdr/cursor-status/herdr-desktop-status.sh` a `~/.cursor/` y **añade** entradas en `~/.cursor/hooks.json` sin sustituir `sessionStart` ni otros hooks existentes. Solo eventos observados: `sessionStart`→`idle`, `beforeSubmitPrompt`→`working`, `stop`→`idle`, `sessionEnd`→`clear`. Guard `HC_TERMINAL_ID`; secuencia `OSC 7501` con `app=cursor-agent` hacia `/dev/tty`; si Cursor ejecuta el hook sin terminal de control, se resuelve el PTY de salida del terminal vivo registrado por `hc get`, comprobando identidad y propietario. Sin hooks de aprobación, sin estados `blocked`/`done` inventados, sin leer transcripciones. Repetir el apply es idempotente; sesiones Cursor ya abiertas requieren reinicio para cargar hooks. En WSL dentro de pestañas Herdr desktop; fuera de Herdr el script no hace nada. Limitación conocida: en Windows nativo el hook puede necesitar adjuntar a la consola del terminal (ver el hilo #98); este paquete cubre el flujo WSL validado en IXATU. Comprobado en Core 0.1.23 y Cursor CLI 2026.12.02: los hooks se ejecutan sin terminal de control y el fallback PTY entrega el estado nativo.

El actual `dotfiles-update` sigue manteniendo el TUI antiguo; no fuerza actualizaciones del nuevo App/Core ni de mods fijados. Revisar nuevas versiones conjuntamente antes de actualizar. FancyZones y cuotas de otros proveedores son mejoras posteriores, no dependencias de este cockpit inicial.

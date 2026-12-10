# Herdr Native - cockpit de ingeniería IXATU

> Capacidad y recuperacion de WSL/HEC: [runbook de recursos](WSL_RESOURCE_RECOVERY.md).

App Windows 0.1.20 y Core 0.1.23 en Windows y WSL, probados en PC-IXATU-08. El TUI anterior (`herdr`, `ixatu-day`) es un runtime independiente: conservarlo solo como fallback explícito. No ejecutar ambos cockpits por defecto. Las tareas diarias anteriores se pueden ejecutar manualmente en Tools; no arrancamos tareas ni DC al crear spaces. No hay un servidor, túnel o MCP nuevo. El conjunto nativo de spaces de la máquina `wsl` constituye el cockpit engineering; App/Core no reutiliza la sesión TUI `ixatu`.

## Instalación inicial (opt-in)

1. En WSL, `cd ~/dotfiles; make install-herdr-native` y, tras revisar, `make install-herdr-native APPLY=1`. No requiere sudo. Se conserva Core 0.1.23; versiones distintas requieren revisión.
2. En Windows, comprobar la política de ejecución corporativa. El script versionado `scripts/install-herdr-native.ps1` admite `-Apply -Register -Distro Ubuntu` (sin parámetros: preview; `-Register`: también inspecciona el registro). Ejecútalo bajo la política vigente, sin modificarla. Si no permite scripts, el operador puede usar el procedimiento oficial aprobado: `irm https://releases.herdr.dev/app/install.ps1 | iex` en PowerShell; comprobar App y Core y registrar una sola vez si falta: `hc machine add --via 'wsl.exe -d Ubuntu -e sh -c' --name wsl`. Verifica `hc machine ls` y `hc exec --on wsl 'hostname; hc --version'`. El instalador oficial revisa checksums; no equivalen a una firma independiente. No actualizar automáticamente a versiones no validadas.
3. Abrir Herdr App desde Inicio. En WSL, ejecutar `python3 scripts/herdr-native.py --configure` y, tras revisar, añadir `--apply`. Conserva los spaces existentes y crea únicamente los ausentes; fusiona `telemetry=false` sin sustituir el resto de settings. `--app` y `--app-home` permiten rutas explícitas. Revisar la distribución y los nombres en `config/herdr/native-spaces.json`. Cerrar/reabrir la App no detiene los agentes del Core.
4. Para el perfil de ingeniería aprobado, seguir [HEC IXATU](#hec-ixatu-nueve-vistas-aprobadas) abajo. El perfil Capacity independiente sigue disponible como alternativa: usa cuatro fuentes MIT fijadas en `config/herdr/capacity/sources.json` y parches/layout derivados del WSK Apache-2.0 `3a5482b6c6b24af9cec2d037890104513c704e91` (licencias conservadas). Son mods de confianza: Git Graph observacional, CI/Pipelines vía `gh` con la identidad WSL existente y Monitor procfs. No introducir credenciales nuevas.

```bash
# WSL: definir APP_HOME con la ruta real del perfil de Windows.
: "${APP_HOME:?Defina la ruta WSL al App Home}"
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

## HEC IXATU: nueve vistas aprobadas

El perfil persiste mediante el renderer y la convergencia existentes de Capacity.
`--hec` conserva el modo stage; `--hec-live` opta por gestionar el perfil en un
App Home existente y no marcado como stage. El selector Ctrl+Shift+L contiene
exactamente estas nueve opciones:

| Vista | Alcance de esta adaptación |
| --- | --- |
| Capacity | pesos iguales graph/terminal; Spaces y Agents nativos; Local CI explícitamente unavailable; Pipelines, CI runs, CPU/RAM WSL y `ixatu-quota` existentes |
| Power Tools | Files/editor/search/Git upstream; panel Git/Files/Search 27%, pestaña nativa 73% con shell real y splits verticales; guardados remotos limitados al WSL de este host |
| Metro | Overview de spaces/tabs/agentes reales mediante un adaptador; controles y Files/Changes nativos; sin el escáner de proyectos upstream |
| Mission Control | hitos, GitHub Projects e issues/PRs abiertos del repo IXATU seleccionado vía `gh` en WSL (hasta 200 issues, 100 PRs, 100 hitos y 500 tarjetas del Project); refresco manual o al cambiar de space |
| T3 | Inbox upstream standalone, tabs nativas y resumen de atención basado en Core; no se instala el controlador que crea un space Home |
| Board | estados de agentes reportados por Core; sin inferir estados por nombres o procesos |
| Agent Usage | gráficos upstream de metadatos Claude/Codex WSL; barra de disponibilidad/cuota de Codex, Claude y Cursor; sin gráficos históricos Cursor |
| Knowledge | categorías de documentos Git en HEAD; solo blobs regulares, sin working tree, symlinks ni rutas con nombres de secretos/credenciales |
| Health | CPU/RAM Windows CIM y WSL procfs, disco/red/swap, almacenamiento, procesos y estado de los conectores, Core y Docker; consultas de solo lectura |

### Persistencia live opt-in
Desde WSL, indicar el App Home real y el nombre de la máquina registrada para
**esa misma distribución WSL** (predeterminado: `wsl`). La ruta del helper de
Health y la de cuotas se generan para ese App Home. Health detecta el nombre
de la distribución mediante `WSL_DISTRO_NAME` o la ruta UNC de su raíz. Para
consultar almacenamiento desde WSL, busca `powershell.exe` en PATH y, si falta,
en la ubicación estándar de Windows PowerShell de las unidades bajo `/mnt`.
Si interop o un diagnóstico no está
disponible, no intenta instalar, iniciar, reparar ni cambiar servicios.

```bash
# APP_HOME: ruta WSL al perfil Windows existente; no apuntar al stage.
: "${APP_HOME:?Defina la ruta WSL al App Home}"
MACHINE=${MACHINE:-wsl}
python3 scripts/herdr-capacity.py --hec-live --app-home "$APP_HOME" --machine "$MACHINE"

# Operador: con la App cerrada; no parar Core ni sus agentes.
mkdir -p -m 700 "$HOME/.local/state/ixatu-herdr"
BACKUP="$HOME/.local/state/ixatu-herdr/hec-$(date +%Y%m%d-%H%M%S)"
python3 scripts/herdr-capacity.py --hec-live --apply --app-home "$APP_HOME" \
  --machine "$MACHINE" --backup "$BACKUP"

# Después de abrir normalmente la App de ese perfil, seleccionar Capacity una vez.
# Windows PowerShell, con el mismo HERDR_APP_HOME si se usa un perfil personalizado:
# herdr-app do layout.switch --name capacity
```

La selección inicial se hace con Herdr: el instalador no escribe `shared.json`
y no fuerza la vista en lanzamientos posteriores. El único cambio de preferencias
del instalador es `ctrl-shift-l` en `global` y `layout:herdr-powertools` de
`keys.json`; conserva el resto y el backup guarda los bytes originales. Un
binding del mismo atajo en otro scope se deja intacto y puede tener prioridad.
No se copian las teclas sintéticas del stage; para otros atajos de Power Tools,
usar los botones incluidos o configurar las teclas de forma explícita en Herdr.
`--sources DIR` reutiliza clones públicos fijados; `DRY_RUN=1` fuerza preview.
Repetir un apply sin cambios no requiere un segundo backup.

Power Tools conserva el 27% de Git/Files/Search y unifica el 58% de trabajo
y el 15% de shell de la revisión en un único 73% de pestaña nativa. App 0.1.20
no ofrece un binding dinámico documentado de `content.terminal` al shell del
proyecto. El shell real es el de la propia pestaña, sin duplicados ni terminal
fijo. Abrir editor/diff enfoca un pane existente o añade un split vertical,
quitando el zoom que lo ocultaría. Si la pestaña no tiene shell, abrirlo en el
proyecto con el control nativo. HEC no crea shells ni cierra panes al abrir
herramientas.

Para un split nuevo con solo el shell, abrir editor/diff debajo, intercambiar
los dos panes con el control nativo de Herdr y arrastrar el divisor hasta
dejar el shell abajo con aproximadamente el 20% de la altura de la pestaña
activa. El panel Git superior conserva su 27% de altura. Al cambiar a
Capacity y volver, ambas vistas muestran la misma pestaña nativa activa y
comparten sus panes y su divisor. No repetir estos pasos en pestañas ya
organizadas; el perfil no reordena ni redimensiona automáticamente.

Rollback (cerrar solo la App antes de restaurar):

```bash
python3 scripts/herdr-capacity.py --app-home "$APP_HOME" --rollback "$BACKUP"
python3 scripts/herdr-capacity.py --app-home "$APP_HOME" --rollback "$BACKUP" --apply
```

Se comprueban todos los hashes antes de escribir; con drift posterior, revisar
manualmente. Restaura únicamente los archivos del manifiesto (incluido
`keys.json` si cambió); no cambia la selección nativa de layout. Si se retira
Capacity, elegir una vista anterior en Herdr. Ni el inicio de Windows ni
`dotfiles-update` vuelven a aplicar el perfil: usar el mismo comando opt-in
para actualizar los assets fijados. No se modifica DevX ni su contrato de launch.

### Fuentes y alcance

Fuentes y avisos: `config/herdr/capacity/sources.json` y
`config/herdr/capacity/hec/{reference.json,NOTICE.md,LICENSE-WSK,NOTICE-WSK}`.
WorkstationKit `v1.2.0` es el tag anotado `1403f6f28d3d4caeaacf7eab324fc68e8285911e`,
que resuelve al merge de PR 27 `b843e91b96e22bb07232824bf8fd8c5e8d50c105`
(Apache-2.0). Se verificó la resolución del tag y las licencias; no se afirma una
firma independiente. DevXKit PR 66, merge `264ca36df84dfbdd04a46d0747dcf090fe91c99a`,
Apache-2.0, aporta solo la separación de ownership: DevX posee launch/evidencia;
este repo posee el perfil corporativo. No se porta DevXKit ni se cambia DevX.
DevX v0.6.1 no tiene `ci observe`: no se invoca ni se inventa. Sin una fuente de
recibos existentes revisada, Local CI muestra unavailable y no lanza CI.

Los gráficos de uso conservan la presentación upstream y sus precios fijados:
son una **estimación equivalente API, no gasto facturado**; no son una tarifa
actualizada ni se asigna un precio supuesto a auto-review. Se usan metadatos de
uso de Claude/Codex y caché de cuota, sin credenciales. No hay persistencia de
histórico adicional, Docker, exploración de otras máquinas ni uploads del
collector. Los módulos de cuota y el hook Cursor existentes no se reconfiguran.
No se instalan Spotify, proveedores personales, launchers, servicios o paquetes.
Omarchy/Over9k anteriores y otros layouts opcionales no se modifican ni entran
en el selector canónico. Las herramientas de edición son código de confianza y sus
acciones requieren interacción del operador; no se ejecutan durante el stage.

### Stage desechable
El destino debe ser **nuevo**. El bootstrap copia solo código/tipos nativos
de una allowlist, registra sus hashes, desactiva telemetría y crea claves y
preferencias sintéticas con Capacity inicial. No copiar el stage al perfil live.

```bash
REHEARSAL=$(mktemp -d)
STAGE="$REHEARSAL/ixatu-hec"
# Solo se leen código/tipos nativos; nunca auth, settings, keys ni shared live.
python3 scripts/herdr-capacity.py --hec --stage-native "$APP_HOME" \
  --app-home "$STAGE" --apply --backup "$REHEARSAL/backup"
# Opcional: --sources DIR reutiliza clones bare públicos fijados.

# Preview de convergencia: no modifica el stage.
python3 scripts/herdr-capacity.py --hec --app-home "$STAGE"

# Repetición idempotente: debe informar 0 changed/new assets.
python3 scripts/herdr-capacity.py --hec --apply --app-home "$STAGE"

# Con clones bare: HEC_TEST_SOURCES=$SOURCES habilita checks del renderer real.
python3 -m unittest discover -s tests/python -p 'test_herdr*.py'
```

Check nativo desde WSL, con App Home aislado y ruta Windows explícita (repetir
por cada mod del payload). `check` no abre una ventana; no valida el layout
completo ni estados async posteriores. Algunos mods nativos consultan
`hc machine ls --json`, de solo lectura, y producen avisos de timers al cerrar
el checker. No equivalen a un fallo de render ni a una validación visual.

```bash
WSLENV=HERDR_APP_HOME HERDR_APP_HOME="$(wslpath -w "$STAGE")" \
  herdr-app.exe check "$(wslpath -w "$STAGE/mods/ixatu-layouts")"
```

La aprobación visual corresponde al snapshot de revisión. `check` no valida
interacciones, foco, ni render diferido; revisar el split nativo en la
próxima sesión normal. El rollback del stage usa el mismo manifiesto y solo
retira los assets gestionados; las carpetas vacías pueden permanecer.

```bash
python3 scripts/herdr-capacity.py --hec --app-home "$STAGE" \
  --rollback "$REHEARSAL/backup"
# Solo para descartar el stage tras revisar el preview anterior:
# añadir --apply; no requiere abrir ni parar App/Core.
```

El stage en `/tmp` es privado (0700) y temporal; no demuestra que los datos
live estén disponibles.

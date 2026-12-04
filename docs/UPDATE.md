# Actualización diaria: `dotfiles-update` y `make update`

**Uso diario** (desde cualquier directorio):

```bash
dotfiles-update
```

**Uso interno** (desde el repo):

```bash
cd ~/dotfiles
make update
```

`dotfiles-update` vive en `~/.local/bin` (Chezmoi) y delega en `make update`. Por defecto usa `$HOME/dotfiles`; override con `DOTFILES_DIR`.

> Si acabas de `git pull` o merge, revisa primero drift Chezmoi con `make chezmoi-drift-report` (ver [OPERATIONS_CHEATSHEET.md](OPERATIONS_CHEATSHEET.md)). Antes de actualizar, ejecuta `make update-check` (read-only).

## Comandos públicos

| Comando | Uso |
|---|---|
| `dotfiles-update` | Rutina diaria desde cualquier directorio (delega en `make update`) |
| `ixatu-day` | Prepara o recupera la sesión diaria declarativa `ixatu` de Herdr |
| `make update` | Mismo flujo, invocado desde `~/dotfiles` |
| `make update-windows` | Ejecuta WinGet y `wsl --update` desde PowerShell/Windows |
| `make update-wsl` | Ejecuta APT (incluido Azure CLI), Node/tooling IA, OpenCode, shell, uv, MCPs e imágenes Docker |
| `make update-projects` | Actualiza proyectos personales como `~/proyectos/jesuserro` y RenderCV |
| `make update-check` | Diagnóstico no mutante de requisitos de actualización y MCPs |
| `make github-identity-check` / `github-identity-check` | Diagnóstico read-only de remotos, cuenta `gh` efectiva y tokens de entorno |
| `make clean-runtime-skills` | Dry-run de higiene en runtime skills (`~/.claude/skills`, `~/.config/opencode/skills`) |
| `make update-ai-skills` | Actualiza manualmente la selección opt-in de skills externos; no forma parte de `make update` |
| `make install-docker-desktop-helper` | Repara explícitamente los symlinks del credential helper de Docker Desktop en WSL |
| `make excalidraw-start` | Arranca el canvas Docker de Excalidraw bajo demanda |
| `make excalidraw-stop` | Detiene el canvas si está activo |
| `make excalidraw-status` | Muestra estado de Docker/canvas y URL |
| `make excalidraw-update` | Descarga imágenes Docker de Excalidraw sin arrancar el canvas |

## Modelo operativo

| Capa | Comando | Responsabilidad |
|---|---|---|
| Bootstrap | `make install*`, `make deps-*` | Preparar una máquina |
| Materialización | `chezmoi apply` | Publicar plantillas, symlinks y secretos en HOME |
| Mantenimiento | `dotfiles-update` / `make update` | Actualizar sistema, runtime y herramientas |
| Proyectos | `make update-projects` | Mantener repos personales fuera del flujo diario |

`make update` no sustituye `chezmoi apply` y no regenera secretos.

En la fase APT, una Azure CLI ya instalada se actualiza mediante el `apt-get
upgrade` general. Si `az` no existe, el flujo llama al instalador idempotente
`scripts/install-azure-cli.sh`; no inicia sesión ni toca `~/.azure`. El resumen
registra la versión anterior y posterior, y conserva como incidente cualquier
fallo de instalación sin detener el resto del mantenimiento.

Para consultar la sesión y suscripción seleccionada sin modificar Azure:
`bash scripts/check-azure-tools.sh`. Para autenticarte manualmente usa
`az login --tenant cafb7744-aedc-4c62-8a02-0474058bbfaa` y verifica la
suscripción con `az account show --query '{id:id,name:name,tenantId:tenantId}' --output table`.
Si necesitas cambiarla, usa `az account set --subscription '<ID>'`
**manualmente** y repite el diagnóstico. No sincronizar `~/.azure`,
tokens ni caches entre equipos, y no registrar credenciales en los logs.

## Windows + WSL

Desde Ubuntu/WSL, `make update` crea un directorio de ejecución en una ruta visible por Windows y WSL. La pestaña WSL ejecuta el mantenimiento Linux; una nueva pestaña PowerShell ejecuta WinGet y `wsl --update`.

PowerShell escribe logs, `windows-results.tsv` y su propio resumen final. WSL no espera a `windows.done` ni bloquea su resumen por el estado de Windows; como máximo informa que la actualización Windows se abrió en una ventana separada.

La consola PowerShell muestra primero `WinGet packages to upgrade`, con la tabla de paquetes pendientes, y después imprime un plan normalizado con `Package`, `Id`, versión actual y versión disponible. La instalación no usa `winget upgrade --all` como ejecución principal: recorre los paquetes uno a uno con `winget upgrade --id <package_id> --exact --silent --accept-package-agreements --accept-source-agreements`, muestra el progreso de cada paquete en tiempo real y conserva logs separados como `logs/windows-winget-upgrade-001-GitHub.cli.log`.

WinGet escribe además `windows-winget-results.tsv`, un TSV real con este header:

```text
package_id<TAB>package_name<TAB>version_before<TAB>version_target<TAB>version_after<TAB>status<TAB>exit_code<TAB>duration_seconds<TAB>log_path<TAB>message
```

Los estados por paquete son `OK` cuando el comando termina y la versión final se verifica o se infiere razonablemente, `WARN` cuando el comando termina pero la verificación queda ambigua, y `FAIL` cuando el comando devuelve un exit code no cero. `windows-results.tsv` mantiene el contrato de resumen de 4 columnas para compatibilidad con el flujo global.

El flujo Windows conserva cuatro artefactos WinGet por run:

- `windows-results.tsv` — contrato global de resultados Windows.
- `windows-winget-results.tsv` — detalle de upgrades/retry paquete a paquete.
- `windows-winget-snapshot.tsv` — snapshot curado de herramientas relevantes.
- `windows-winget-inventory.tsv` — inventario completo de cobertura WinGet, escrito como UTF-8 sin BOM.

El inventario completo usa este header:

```text
package_id<TAB>package_name<TAB>installed_version<TAB>available_version<TAB>source<TAB>coverage_status<TAB>update_selected<TAB>duplicate_count<TAB>message
```

Clasifica paquetes como `upgradeable`, `covered-no-update`, `unknown-version` o `ambiguous-or-unmanaged`; el estado `missing` se reserva para herramientas curadas esperadas que no aparecen en el snapshot. Si varias entradas instaladas comparten `package_id`, conserva la clasificación principal, rellena `duplicate_count` y lo indica en `message`. La consola muestra por defecto los contadores de cobertura, la ruta del TSV y una tabla `WinGet managed apps` con `Before`, `After` y `Result` para apps `covered-no-update`, `upgradeable` y `unknown-version`; excluye `ambiguous-or-unmanaged`. El inventario completo sigue en `windows-winget-inventory.tsv`; con `-Verbose` puede mostrarse una vista previa corta.

`--include-unknown` es opt-in: usar `-IncludeUnknown` al invocar `scripts/update/update-windows.ps1` o exportar `DOTFILES_WINGET_INCLUDE_UNKNOWN=1` antes de lanzar `make update`. Para reintentar solo fallidos, usar `-RetryFailedFromTsv <windows-winget-results.tsv>`; desde WSL, `DOTFILES_WINGET_RETRY_FAILED_FROM_TSV=/mnt/c/.../windows-winget-results.tsv` se traduce con `wslpath -w` antes de abrir PowerShell.

El parser operativo de resultados por paquete vive en `scripts/update/update-windows.ps1`. El script `scripts/update/parse-winget-log.py` es auxiliar para diagnóstico/tests desde WSL y no es dependencia runtime obligatoria de Windows. Ambos se validan contra fixtures pequeños en `tests/fixtures/winget/` para reducir drift semántico sin consolidar los parsers.

`wsl --shutdown` no se ejecuta automáticamente. Si `wsl --update` indica que conviene reiniciar WSL, el resumen lo muestra como acción posterior para ejecutar manualmente desde PowerShell cuando la sesión WSL haya terminado.

## Cursor Agent CLI (WSL)

`dotfiles-update` instala o actualiza **Cursor Agent CLI** desde el instalador oficial
de Cursor, a traves de `scripts/install-cursor-agent.sh`. Se ejecuta en la fase
**Cursor Agent**, despues de OpenCode, y su version aparece en `Tool snapshot`
como **Cursor Agent CLI**. El mismo resumen muestra tambien la version de
**Claude Code CLI** (bootstrap si falta; conserva una instalación funcional).
Los ejecutables `agent` y `cursor-agent` quedan
en `~/.local/bin`; no cambia el Cursor de Windows, ni `.zshrc`, ni credenciales.

Instalacion o mantenimiento acotado (sin APT ni Windows):

```bash
cd ~/dotfiles
bash scripts/install-cursor-agent.sh
agent --version
agent status
```

La instalacion no autentica automaticamente la CLI. Para vincularla con tu
cuenta Cursor mediante el navegador, ejecuta `agent login` en tu terminal WSL;
despues valida con `agent status`. No introduzcas API keys en el repositorio,
en prompts, ni en `dotfiles-update`. El estado de autenticacion no se incluye
en el snapshot: solo se muestran versiones. Si se necesita automatizar desde
el Director (DC), `agent -p --output-format text --model auto` permite un flujo
no interactivo **solo despues de completar login** y con permisos de ejecucion
limitados a la wave autorizada. No usar `--force` por defecto.

El wrapper instala desde `https://cursor.com/install` por HTTPS cuando falta
el agente; si ya esta instalado ejecuta `agent update` del fabricante. Los tests
Bats de esta ruta son `tests/bats/system/cursor-agent-update.bats`. La descarga
no consume llamadas a modelos; una invocacion `agent -p` si puede consumir cuota.

## Claude Code y Herdr (Ubuntu/WSL)

El lunes, en cada workstation WSL, ejecuta `dotfiles-update`. En la fase Linux
`tools`, después de Codex/OpenCode/Cursor, se instala Claude Code si falta y se
convergen los hooks Herdr de los agentes presentes: Claude, Codex, OpenCode y
Cursor (`cursor-agent`). Esta integración pertenece al flujo WSL; no instala
Claude ni Herdr en Windows. Sus pasos registran estado, logs y versiones; un
fallo no bloquea las demás herramientas.

Bootstrap manual acotado, sin APT ni mantenimiento integral:

```bash
make install-ai-workspace DRY_RUN=1  # preview sin descargas ni escrituras
make install-ai-workspace           # Claude primero; Herdr después
make install-claude-code            # solo Claude, si falta
make install-herdr                  # mantenimiento explícito de Herdr stable
```

Estos targets siguen fuera de `make install`. Claude usa el
[instalador nativo oficial](https://code.claude.com/docs/en/setup) descargado a
un temporal, validado con `bash -n` y ejecutado con `bash <installer> stable`;
el instalador de Anthropic verifica el checksum del binario. La presencia de
`~/.claude` no basta: se comprueba el ejecutable y `--version`. Si ya funciona,
se conserva su instalación y canal; si existe pero falla, se informa del error
para repararlo manualmente. El wrapper no edita configuración ni archivos rc.

El updater llama a Herdr con `--skip-update`: instala el runtime stable si falta,
pero no actualiza ni cambia el canal de un runtime existente. Un canal preview
produce un fallo con indicación de ejecutar `make install-herdr` manualmente
cuando convenga; ese target conserva su actualización explícita habitual.
Los hooks se instalan/refrescan mediante la CLI de Herdr solo cuando no están
actualizados. No se paran procesos ni se eliminan PID/locks. No se instalan
Firstmate, Pi, mise ni otros agentes mediante estos nuevos targets.

No se inicia autenticación interactiva ni se guardan credenciales en el repo.
El login sigue siendo una acción humana en cada máquina cuando sea necesario.

## Jornada IXATU con Herdr

`ixatu-day` prepara o reutiliza la sesión persistente y aislada `ixatu`. No
modifica la sesión experimental `ixatu-lab` ni cambia el comportamiento del
comando normal `herdr`. La topología se declara en
`config/herdr/workday.toml`: añadir o retirar un proyecto se hace en ese archivo,
sin cambiar el launcher. Un directorio ausente se omite con un aviso y nunca se
clona automáticamente.

Antes de publicar el comando por primera vez en una máquina, revisar y aplicar
solo su plantilla Chezmoi:

```bash
dotfiles-apply --check ~/.local/bin/ixatu-day
dotfiles-apply --apply ~/.local/bin/ixatu-day
```

`dotfiles-update` no ejecuta este apply. Después de materializar el symlink:

```bash
ixatu-day --dry-run  # diagnóstico: no crea sesión, tabs ni procesos
ixatu-day            # reconcilia y adjunta la sesión ixatu
```

La reconciliación crea solo workspaces y tabs ausentes, conserva la disposición
existente y evita ejecutar comandos en panes ocupados por agentes u otros
procesos. Desktop Commander se detecta también fuera de Herdr mediante `/proc`;
si ya está activo, el tab muestra un aviso en vez de iniciar otra instancia.

`dotfiles-update` y `uv run devx vault status` se admiten en sus tabs una sola
vez por fecha local y dispositivo. Herdr envía al tab una orden corta de
`ixatu-day` en lugar de un comando de seguimiento largo, para que la salida
resulte legible con Powerlevel10k. El claim y el resultado se guardan bajo
`~/.local/state/ixatu/` con escrituras atómicas, por lo que dos invocaciones
concurrentes no duplican las tareas. Un intento fallido queda registrado y no se
repite automáticamente ese día. Para relanzarlo manualmente, ejecutar el comando
directamente en su tab; `ixatu-day` no ejecuta `devx vault publish`.

## Node y GitNexus

La política del repo exige Node `>=22`. `make install-node-stack` instala NodeSource `24.x`, una fuente externa de paquetes APT firmada y configurada con `signed-by`. Esto evita depender de `nvm`/`fnm` en shells no interactivos y mantiene `node`, `npm` y `npx` disponibles para Make, MCPs y GitNexus.

`make update-wsl` valida la versión de Node antes de actualizar herramientas Node/IA. Si el proceso fue lanzado desde un IDE o agente con un `PATH` sombreado por un Node incompatible, pero existe un runtime gestionado compatible, el bloque Node/tooling se ejecuta dentro de un overlay temporal que fija `node` al runtime gestionado. Esto afecta a `make update` y `make update-tools`, no al proceso padre ni al resto de bloques de actualización.

El runtime gestionado por defecto es `/usr/bin/node`, coherente con NodeSource/APT. Puede sobreescribirse con `DOTFILES_MANAGED_NODE_BIN`. La major mínima puede ajustarse con `DOTFILES_NODE_MIN_MAJOR` y el prefijo user-space de npm con `DOTFILES_NPM_PREFIX`.

`make update-check` diagnostica el Node efectivo, el candidato gestionado y si `make update-tools` podrá autorrecuperarse. No crea overlays, no instala Node y no modifica `PATH`, Cursor Server ni ficheros de shell.

También ejecuta diagnósticos read-only para dos riesgos operativos frecuentes:

- Superficie AI en el checkout: `.claude/` no pertenece a `~/dotfiles`; es runtime de HOME. Si aparece, `update-check` muestra un warning y el comando manual sugerido (`rm -rf ~/dotfiles/.claude/`), pero no borra nada.
- Identidad GitHub: `github-identity-check --offline --warn-only` muestra remotos, `user.name`, `user.email`, presencia de `GH_TOKEN`/`GITHUB_TOKEN` sin imprimir valores, disponibilidad de `gh` e inferencia conservadora del perfil casa/oficina. Este modo no llama a `gh api` ni `gh repo view`.

Para consultar cuenta efectiva y permisos con red explícita:

```bash
github-identity-check --online
```

## Skills externos opt-in

Matt Pocock Skills es una capa externa de fallback documentada en
`ai/assets/external-skills/mattpocock/`. La v1 instala el catálogo completo de
`mattpocock/skills`:

```bash
make install-mattpocock-skills
make update-ai-skills
```

El comando subyacente es `npx skills add mattpocock/skills -y -g`. Tras instalar,
el script elimina symlinks accidentales de Matt bajo `ai/assets/skills/` (esa ruta
queda reservada al catálogo local canónico).
`make update` no ejecuta este flujo. Si existe un skill local equivalente bajo
`ai/assets/skills/`, gana el skill local.

## Runtime skills

Las fuentes versionadas de skills viven en `ai/assets/skills/`. Las superficies runtime permitidas para limpieza local son únicamente:

- `~/.claude/skills`
- `~/.config/opencode/skills`

El checkout no debe contener `.claude/`; si aparece, trátalo como superficie runtime accidental, no como fuente.

Para inspeccionar runtime skills sin borrar:

```bash
make clean-runtime-skills
```

El limpiador es dry-run por defecto. Solo borra symlinks rotos con doble intención explícita:

```bash
scripts/clean-runtime-skills.sh --prune-broken-symlinks --yes
```

No borra symlinks válidos, archivos regulares, directorios ni roots que sean symlinks. `make update` no ejecuta esta limpieza.

## pnpm

La política de mantenimiento converge `pnpm` a major 11. `make update-wsl` actualiza primero Corepack en el prefijo npm de usuario y activa `pnpm@latest-11` desde rutas user-space, sin escribir en `/usr/bin` ni modificar ficheros de shell.

`pnpm` 11 requiere Node compatible. Cuando el bloque Node/tooling usa overlay temporal, `npm`, Corepack y `pnpm` del prefijo user-space se ejecutan bajo el Node gestionado compatible. El éxito se valida siempre ejecutando `pnpm --version`. Si Corepack actualizado no deja un `pnpm` 11 funcional, el flujo registra un `WARN` y usa fallback explícito con `npm install -g --prefix=<prefijo-usuario> "pnpm@^11"`. El snapshot mantiene versiones limpias; el método final aparece como mensaje separado.

## Serena y development tooling global

La workstation mantiene estas capacidades globales sin imponerlas a los proyectos:

- Serena: `serena-agent==1.7.0` como `uv tool` aislado; `make install-serena` converge missing/drift y no usa el venv MCP compartido.
- Ruff y ty: `uv tool install|upgrade` durante el bloque de herramientas.
- Pyright: paquete npm oficial `pyright` bajo el prefijo global de usuario.
- Taplo: binario oficial 0.10.0 fijado, con SHA-256 por arquitectura; no requiere Cargo.

Para previsualizar Serena/Taplo sin instalar: `make install-serena DRY_RUN=1` y `make install-taplo DRY_RUN=1`. Los repos siguen prefiriendo sus versiones fijadas (`uv run ...`, scripts npm o lockfiles); CI no debe depender de estas versiones globales.

El resumen final de `dotfiles-update` conserva transiciones Before/After para lo mantenido y completa el estado post-mantenimiento de Python, Node/npm/pnpm/uv, Ruff, Pyright, ty, Taplo, ripgrep, ast-grep, GitNexus, Serena, actionlint, yamllint, gitleaks, osv-scanner, Codex, OpenCode y Supabase CLI. Una herramienta ausente aparece como `unavailable` y no interrumpe la captura.

## Supabase CLI estable (Linux/WSL)

El bloque `tools` de `make update-wsl` (también `make update-tools` y el flujo
habitual `dotfiles-update`) instala o actualiza `~/.local/bin/supabase` mediante
`scripts/install-supabase-cli.sh`, independientemente de Node/npm. El `Tool
snapshot` muestra `Supabase CLI` con Before/After e installed/updated/unchanged;
si falta, aparece unavailable. Un fallo se registra como incidencia con log
`wsl-supabase-cli.log`, conserva el binario anterior y permite continuar el flujo.

El instalador resuelve el tag en la API oficial
[`releases/latest`](https://api.github.com/repos/supabase/cli/releases/latest)
en cada ejecución. Exige `draft=false`, `prerelease=false`, tag `vX.Y.Z` y assets
oficiales únicos. Descarga `supabase_X.Y.Z_linux_amd64.tar.gz` o
`supabase_X.Y.Z_linux_arm64.tar.gz` y `checksums.txt` de la misma release por HTTPS.
No acepta checksum ausente, duplicado o inválido ni continúa si falla la red.
Comprueba SHA256, extrae solo el binario a staging privado en el filesystem de
destino, comprueba `--version` y `--help` y publica con rename atómico. Si la
versión gestionada ya coincide, no descarga el tarball ni reescribe el binario.
Los symlinks existentes se sustituyen sin escribir en su destino.

Comandos humanos: `make install-supabase-cli` para converger a stable,
`make install-supabase-cli DRY_RUN=1` para previsualizar sin red ni escrituras.
Requiere curl, jq, sha256sum, tar y timeout (tooling Linux existente).
`SUPABASE_CLI_TARGET_DIR` permite aislar el destino en pruebas y también lo usa
el snapshot; no se edita PATH ni configuración del shell. La ruta gestionada se
sondea explícitamente, por lo que otra instalación anterior en PATH debe revisarse
manualmente con `command -v supabase`.

Verificado el 2026-11-25: [latest apunta a v3.4.0](https://github.com/supabase/cli/releases/latest),
con [tarballs versionados y checksums.txt](https://github.com/supabase/cli/releases/expanded_assets/v3.4.0).
La versión no está fijada en código. CLI v3 introduce cambios de comandos y
configuración: consultar la [migración oficial](https://supabase.com/docs/guides/local-development/cli/migrating-to-v3)
antes de usarlo en proyectos existentes.

Este paso solo mantiene el ejecutable: no usa npm global, no instala otro gestor,
no hace login/link/start/db push, no cambia recursos cloud ni arranca Docker.
La [referencia oficial](https://supabase.com/docs/reference/cli/introduction) y
`supabase --help` describen los comandos; cualquier operación de proyecto se
realiza aparte, con autorización propia.

## Excalidraw MCP

Excalidraw ya no usa checkout local ni `dist/index.js`. La modalidad canónica es Docker upstream:

- Canvas: `ghcr.io/yctimlin/mcp_excalidraw-canvas:latest`
- MCP stdio: `ghcr.io/yctimlin/mcp_excalidraw:latest`

El canvas se arranca solo bajo demanda con `make excalidraw-start` y se abre en `http://127.0.0.1:3210`. Docker publica el puerto estable `3210:3000`: `3210` queda reservado en el host para Excalidraw, mientras el contenedor mantiene su puerto interno `3000`. El puerto host `3000` queda libre para Store ETL/Dagster.

Los clientes MCP Docker publican el servidor avanzado con el nombre lógico `excalidraw_canvas` y conectan con el canvas mediante `EXPRESS_SERVER_URL=http://host.docker.internal:3210`. El nombre genérico `excalidraw` queda reservado para cualquier superficie simple que pueda exponer un cliente; no debe usarse para edición agentiva avanzada. `make update` puede descargar imágenes con `make excalidraw-update`, pero nunca deja el canvas arrancado.

Si Docker Desktop está apagado durante `make update`, ese bloque opcional aparece como `SKIP` y no cuenta como incidencia por sí solo. Cuando Docker vuelva a estar disponible, puedes refrescar Excalidraw aparte con `make excalidraw-update`.

En WSL, Docker puede necesitar un credential helper configurado en `${DOCKER_CONFIG:-$HOME/.docker}/config.json`. `make update` y `make excalidraw-update` diagnostican si una imagen concreta requiere un helper como `docker-credential-desktop.exe` o `docker-credential-desktop` y el comando exacto no está en `PATH`; no reparan esa configuración de forma silenciosa. Para crear los symlinks user-space bajo `~/.local/bin`, ejecuta:

```bash
make install-docker-desktop-helper
```

El reparador respeta `credsStore` y `credHelpers`, no edita `config.json`, y crea el nombre exacto que Docker intentará ejecutar para la configuración activa. Si Docker Desktop está instalado en una ruta no estándar, define `DOCKER_DESKTOP_CREDENTIAL_HELPER_SOURCE` con la ruta del ejecutable helper de Windows.

El acceso a ficheros del MCP queda deliberadamente acotado: los clientes lanzan el contenedor efímero con `EXCALIDRAW_EXPORT_DIR=/workspace/excalidraw` y un bind mount estrecho desde la ruta resuelta por Chezmoi (`data.ai.excalidraw_workspace_host`, o `data.ai.obsidian_vault_path` + `/excalidraw`) a `/workspace/excalidraw`. Esto mantiene la protección de path traversal y evita montar todo el vault.

Los diagramas maestros viven como `.excalidraw` en los vaults de Obsidian. Las notas nativas de Obsidian usan `.excalidraw.md`, pero para agentes hay que importar el sidecar `.excalidraw`, no el wrapper `.md`. SVG es la salida recomendada para Markdown/PDF técnico; PNG queda para compatibilidad.

Regla de rutas para agentes: no pases rutas WSL `/mnt/c/...` a `import_scene`, `export_scene` ni `export_to_image`. Usa rutas internas del contenedor MCP, por ejemplo:

```text
/workspace/excalidraw/mcp-test/drawing-input.excalidraw
/workspace/excalidraw/mcp-test/drawing-canvas-modified.excalidraw
/workspace/excalidraw/mcp-test/drawing-canvas-modified.svg
```

## Logs y troubleshooting

Cada ejecución crea logs bajo un directorio `dotfiles/update-runs/<timestamp>-<pid>/logs`. El resumen final indica esa ruta.

`make update-wsl` no instala `mcp-server-fetch` como herramienta persistente (`uv tool install`). El MCP fetch usa `uvx` en runtime; ver `docs/MCP_TAXONOMY.md`.

Comandos útiles:

```bash
make update-check
make excalidraw-status
make ai-mcp-governance
make ai-cursor-check
```

Si las plantillas MCP cambian, ejecuta:

```bash
make ai-mcp-governance
make ai-mcp-generate APPLY=1
chezmoi --source="$HOME/dotfiles" diff ~/.cursor/mcp.json ~/.codex/config.toml ~/.config/opencode/opencode.json
chezmoi --source="$HOME/dotfiles" apply ~/.cursor/mcp.json ~/.codex/config.toml ~/.config/opencode/opencode.json
```

La secuencia anterior publica solo las superficies MCP globales gestionadas por Chezmoi. Para materializar otros cambios de dotfiles no relacionados con MCPs, revisa el diff de Chezmoi antes de aplicar un `chezmoi apply` general.

Un checkout histórico en `~/mcp-servers/excalidraw-mcp` queda obsoleto. No se borra automáticamente; puedes retirarlo manualmente cuando hayas validado la migración Docker.

### IXATU Desktop Commander local

`dotfiles-update` includes **Desktop Commander** (the actual local installation
under `~/.local/share/ixatu-mcp`) and **Tunnel Client** (the executable under
`~/.local/bin`) in the `Tool snapshot`. The updater checks npm and GitHub's
latest stable release respectively. A newer Desktop Commander is installed with
its exact version, npm integrity verification, lockfile, and scripts disabled
into `~/.local/share/ixatu-mcp-staged/<version>`. By default it then invokes
verified activation: DC 0.x accepts only patches within the same minor; DC 1+
accepts minor/patch updates within the same major. Other versions remain
`PREPARED` / `ACTIVATION_PENDING`. `DOTFILES_MCP_AUTO_ACTIVATE=0` disables automatic
activation of both local MCPs (DC staging and version checks continue).
The snapshot reports the active version after successful DC activation. Tunnel
Client is only **staged** during update (exact `tunnel-client-v<version>-linux-{amd64,arm64}.zip`, `SHA256SUMS.txt`,
`unzip` extract); the updater never swaps `~/.local/bin/tunnel-client` or restarts
services. Activate from an independent WSL terminal via the repo binary (Chezmoi
symlink not required):

```bash
/path/to/dotfiles/bin/dotfiles-tunnel-activate --status
/path/to/dotfiles/bin/dotfiles-tunnel-activate 0.0.22        # dry-run
/path/to/dotfiles/bin/dotfiles-tunnel-activate 0.0.22 --apply
```

`--apply` restarts `ixatu-wsl-mcp.service` and `ixatu-azure-mcp-pilot.service`,
then verifies `http://127.0.0.1:49187/readyz`, `http://127.0.0.1:49188/readyz`,
and `/proc/MainPID/exe` tunnel versions. Staging failures warn and leave the
global updater running.

#### Verified activation

`dotfiles-dc-activate` is published through the existing Chezmoi symlink pattern;
the updater calls the activator from its own checkout. The explicit internal
`--updater-apply` mode enforces the conservative version policy and opt-out.
Ordinary `--apply` retains its existing manual, verified behavior.
Run the daily updater from an independent WSL terminal. When the caller belongs
to `ixatu-wsl-mcp.service`, automatic DC activation stays pending to avoid killing
the caller before its summary. No detached daemon or background job is added.
Agents exercise mutations only with mocked commands and a temporary HOME.

```bash
dotfiles-dc-activate --status          # default: read-only active/staged listing
dotfiles-dc-activate 0.3.4             # validate staged candidate; dry-run
# Manual activation from a separate WSL terminal: interrupts ChatGPT's tunnel.
# Default health URL is http://127.0.0.1:49187/readyz
dotfiles-dc-activate 0.3.4 --apply
# Optional override if this computer uses a different tunnel port:
# dotfiles-dc-activate 0.3.4 --apply --health-url http://127.0.0.1:49188/readyz
```

An exact stable version newer than active is required. Already active is a
no-op; absent stages, prereleases, downgrades and conflicting modes fail.
Preflight requires a loaded, active `ixatu-wsl-mcp.service`, matching package
metadata, exact root dependency and package versions in npm lockfiles,
matching valid sha512 SRI in the install and hidden lockfile, and Node engine
compatibility with the invoking Node using the installed npm's semver library. This checks the
recorded integrity metadata; npm verified archive bytes when staging. It does
not independently authenticate an installed tree modified by its owner.
No candidate code or install scripts run during validation; no network
package resolution occurs.

HOME and ancestors down to both runtime roots must be real, owned directories,
without group/other write access. Candidate contents reject external/dangling
symlinks, special files, hardlinks and writes by other users; internal npm
symlinks are allowed. Correct unsafe permissions manually after reviewing
ownership. Activation uses same-filesystem directory renames, an exclusive
`flock` on the share directory and a unique
`ixatu-mcp-rollback-<active-version>-<random>` backup, preserving older backups.
Dry-run/status create no locks, backups or logs. The lock serializes this CLI;
do not run the updater or modify staging concurrently with human activation.

`--apply` and authorized `--updater-apply` stop the service, moves active to backup, moves staged to
active, and starts the service. For up to 30 seconds it retries service
readiness, active metadata version, a Desktop Commander process under the
service's MainPID (including nested descendants, with the active package path
in its command), and HTTP health. The health URL must use literal HTTP
loopback, without credentials, queries or fragments. Curl ignores `.curlrc`, bypasses proxies, accepts only HTTP 2xx,
does not follow redirects and discards response bodies. Use a read-only `/health`
or `/health/control-plane` endpoint; the script never invokes MCP tools or
prints service environment/health bodies. The default is the dedicated DC port 49187; Azure uses 49188 independently.

Failure or HUP/INT/TERM triggers rollback: stop the candidate before moving
it back to staging, restore the backup and start/check the previous runtime.
The command exits nonzero even after successful rollback; the failing stage
is retained for inspection/retry. If stopping or restoration fails, copies
are retained and manual recovery is reported. SIGKILL, power loss and storage
failure cannot be recovered by a shell trap: inspect the preserved backup
from a separate terminal. Success keeps the previous runtime as a rollback
backup; final output failure cannot reverse a successful activation.

Regression tests: `make bats-dc-activate` (temporary HOME, mocked
systemctl/curl/pgrep); also included in `make test-ci`.

The Python CI quality step uses Ruff's correctness rules for the existing
Python tree, and initially gates ty and Pyright on the winget log parser;
expanding full-repository typing requires resolving older typing diagnostics.

Azure MCP uses an independent pinned-launcher transaction, including offline MCP
catalog/schema preflight and rollback: [Azure pilot updates](ops/azure-mcp-pilot.md#versiones-en-dotfiles-update).

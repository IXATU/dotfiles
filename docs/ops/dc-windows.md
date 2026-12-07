# IXATU Desktop Commander Windows — POC #49

Estado: **aceptación funcional nativa PASS comunicada por el director el 2026-12-07**.
El runtime Windows privado está instalado y operativo en el piloto; esta preparación del PR
solo cambia fuentes y documentación, sin tocar esa instalación ni repetir sus pruebas live.
Piloto exclusivo PC-IXATU-08. PC-IXATU-09 requiere una validación posterior.
[Issue y aceptación](https://github.com/IXATU/dotfiles/issues/49).

## Aceptación nativa comunicada por el director (2026-12-07)

Esta tabla registra evidencia del operador/director. El agente no vuelve a consultar el runtime,
conectores, secretos o servicios para preparar este PR, y no guarda valores ni logs sensibles.

| Comprobación | Resultado comunicado |
| --- | --- |
| Runtime Windows privado y PS5.1 | Instalado; 51 assertions PS5.1 PASS sobre el snapshot revisado. |
| Entradas WSL con staging NTFS | `make dc-windows-plan`, `status` y `verify` PASS. |
| ChatGPT DC Windows real | PowerShell reporta Win32NT; perfil/OneDrive reales y winget/git utilizables. |
| Credencial del túnel | Runtime key ausente del entorno del hijo DC. No se registra su valor. |
| Archivos y búsqueda | Escritura, lectura, búsqueda y limpieza de archivo nativo PASS. |
| Parada aislada | Stop terminó un descendiente desechable del piloto. |
| Tarea programada | Limited + Interactive registrada y arrancada; ChatGPT reconectó, HTTP 200. |
| Coexistencia | DC WSL 49187 y Azure 49188 continuaron HTTP 200. |

**Pendientes explícitos:** el trigger al login está configurado, pero no se ha hecho logout/login
real. No se ha probado un cambio real de versión con Update/rollback. Los fixtures de promoción
no sustituyen esa prueba. PC-IXATU-09 sigue fuera de este piloto. Se mantienen pendientes también
la revisión/CI del PR; no se declara merge, release ni aceptación de esas pruebas restantes.

## Preferencia diaria: dos DC locales y Remote como respaldo

- DC local **WSL** para shell, repos, archivos y herramientas Linux.
- DC local **Windows** para PowerShell, rutas/perfil/OneDrive y herramientas Windows.
- **Remote Desktop Commander oficial** como fallback explícito si el local adecuado no está
  disponible. No se provisiona ni activa otro Remote automáticamente en este flujo.

El director elige el conector por sistema operativo y tarea; no hay router ni dashboard adicional.
Los dos locales conservan túnel/credencial/runtime separados. Azure sigue independiente.

## Discovery verificable (2026-12-07)

| Componente | Evidencia y decisión |
| --- | --- |
| DC WSL actual | `bin/dotfiles-dc-activate`, `scripts/update/lib/dc_local.sh`: npm local fijado, staging, validación y activación separadas; systemd de usuario y readyz 49187. El activador compartido de túnel también reinicia Azure 49188: no reutilizarlo para Windows. |
| PowerShell existente | `scripts/update/update-windows.ps1` y `scripts/install-herdr-native.ps1`: scripts versionados, comandos nativos y preview opt-in. Reutilizamos la forma de operación; no llamamos al updater (muta WSL/winget) ni a sus logs de salida cruda. |
| tunnel-client | [Release oficial v0.0.21](https://github.com/openai/tunnel-client/releases/tag/v0.0.21), [API de artefactos](https://api.github.com/repos/openai/tunnel-client/releases/tags/v0.0.21), [SHA256SUMS](https://github.com/openai/tunnel-client/releases/download/v0.0.21/SHA256SUMS.txt). ZIP **Windows amd64 descargado y hash comprobado**, coincidente con SHA256SUMS y digest GitHub. Miembros: `tunnel-client.exe`, `cloudflared.exe`, `cloudflared-manifest.json`, licencias/NOTICE/SBOM. Se conserva el acompañante; no se ejecutó ninguno. |
| Configuración/transporte | [Referencia fijada](https://github.com/openai/tunnel-client/blob/v0.0.21/docs/configuration.md): `run --config`, `control_plane.api_key: env:...`, comandos stdio, `mcp.stdio_failure_policy: exit`, health loopback. [Creación del hijo](https://github.com/openai/tunnel-client/blob/v0.0.21/pkg/mcpclient/stdio_command.go) usa `exec.Command(argv...)`; [parser y pruebas](https://github.com/openai/tunnel-client/blob/v0.0.21/pkg/runtimeconfig/shared_config_test.go) cubren comillas/espacios. Usamos rutas absolutas con `/` dentro del comando YAML para evitar escapes de rutas Windows. La evidencia funcional posterior está en la tabla de aceptación; el discovery no implicó activar esos EXE. |
| DC local | [Metadata npm 0.3.5](https://registry.npmjs.org/@wonderwhy-er/desktop-commander/0.3.5), [tarball](https://registry.npmjs.org/@wonderwhy-er/desktop-commander/-/desktop-commander-0.3.5.tgz), [repositorio oficial](https://github.com/wonderwhy-er/DesktopCommanderMCP). Tarball descargado y SHA512 comprobado: `bin.desktop-commander=dist/index.js`, `engines.node >=22.12.0`. El artefacto usa stdio sin flag, admite `--no-onboarding`; `dist/config.js` usa `os.homedir()/.claude-server-commander`; `dist/utils/capture.js` admite `DESKTOP_COMMANDER_DISABLE_TELEMETRY=1`. `dist/utils/shell.js` soporta PowerShell Windows. No se usa `setup`, `remote`, npx latest ni configuración Claude global. |
| Precarga Chrome | `dist/index.js` llama `ensureChromeAvailable()` al inicializar MCP, y `dist/tools/pdf/markdown.js` puede descargar Chrome. Se retira **solo esa llamada** mediante sustitución exacta verificada por SHA256 antes/después, declarada en `artifacts.json`. Sin flags inventadas. PDFs/navegador quedan fuera del piloto; esas herramientas podrían descargar Chrome si se invocan. No se añaden automatizaciones GUI. |
| Perfiles PowerShell | El `dist/utils/shell.js` publicado lanza PowerShell 5.1 con `-Command` sin `-NoProfile`. Un segundo parche exacto, con SHA256 antes/después, añade `-NoProfile -NonInteractive` a esa rama. Evita importar perfiles/credenciales existentes en el flujo por defecto. No cambia perfiles ni políticas del usuario. |
| Node | [ZIP oficial v22.22.0 win-x64](https://nodejs.org/dist/v22.22.0/node-v22.22.0-win-x64.zip), [checksums](https://nodejs.org/dist/v22.22.0/SHASUMS256.txt). Descargado y SHA256 comprobado; contiene `node.exe` y `node_modules/npm/bin/npm-cli.js`. No se ejecutó el binario Windows. |
| Config privada (review) | Ni el artefacto 0.3.5 ni [config.ts upstream](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/master/src/config.ts) ofrecen un override. Parche de una línea en `dist/config.js`: `IXATU_DC_CONFIG_DIR` cambia **solo CONFIG_DIR**, conserva `USER_HOME=os.homedir()`. Es una extensión local explícita, no una flag upstream inventada. |
| Ripgrep (review) | [@vscode/ripgrep 1.18.0](https://registry.npmjs.org/@vscode/ripgrep/1.18.0) no tiene lifecycle scripts; `lib/index.js` resuelve el binario de `@vscode/ripgrep-win32-x64`. Ambos tarballs verificados contra SHA512 del lock; **rg.exe Windows probado nativamente** con búsqueda en stdin. No necesita postinstall. |
| Protección | [ConvertFrom-SecureString en Windows PowerShell](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.security/convertfrom-securestring?view=powershell-5.1): sin `-Key` usa DPAPI. Archivo propio con DACL privada, solo usuario y SYSTEM; entrada mediante `Read-Host -AsSecureString`. |
| HEC/DevX | [Contrato del repo](../HERDR_NATIVE.md), [launch existente](https://github.com/IXATU/devx/blob/main/docs/runbooks/herdr-native-launch.md). Se reutilizan la pestaña del implementador y terminales existentes. Sin cambios en DevX ni HEC; sin dashboard nuevo. Esta sesión recibió `HC_TERMINAL_ID=t1d`; `hc get --json` no pudo abrir el lock Core desde el sandbox (read-only), por lo que su estado no se da por confirmado. |

Los valores aprobados viven en [`artifacts.json`](../../config/dc-windows/artifacts.json).
El lockfile v3 fija 664 paquetes además del proyecto raíz, con URL pública e integridad SHA512.
Los JSON de esta carpeta fuerzan LF mediante `.gitattributes` para conservar los hashes en Windows.
Los checksums prueban correspondencia con los bytes revisados, no constituyen una firma independiente.
Las descargas de discovery y el motor de pruebas temporal quedaron en `/tmp`, sin instalación del conector.

## Diseño tras revisión del director

```text
Terminal Windows existente / tarea login opt-in (Interactive, Limited)
  -> powershell.exe 5.1 -NoProfile -File control/dc-windows.ps1 -Action Run -Apply
     -> Job privado (supervisor y descendientes)
        -> tunnel-client.exe run --config windows.yaml
           -> Node control/dc-child.cjs -> DC stdio -> PowerShell nativo -NoProfile
```

Raíz propia `%LOCALAPPDATA%\IXATU\dc-windows`, DACL solo SID actual/SYSTEM:

| Ruta | Uso |
| --- | --- |
| `control/`, `runtime/` | Scripts estables + versiones aprobadas. Se actualizan/restauran como pareja. |
| `dc-data/` | Solo config DC y su log interno. **No es un home Windows alternativo.** |
| `runtime-key.dpapi` | Nueva clave Windows introducida manualmente, DPAPI CurrentUser. |
| `connection.json`, `windows.yaml` | ID nuevo y referencia `env:IXATU_DC_WINDOWS_KEY`, nunca valor de clave. |
| `runtime/installation.json` | Versiones y nueve hashes críticos, no inventario de todo node_modules. |
| `running.json`, `stop-<nonce>` | PID + creación + nonce para comunicar stop a la instancia propia. |
| `last-run.json` | Última fase, código de salida y categoría fija; sin texto upstream ni claves. |
| `backups/<id>/`, `previous.json` | Pareja anterior y cadena de rollback; sin duplicar la clave o `dc-data`. |

Se conservan los valores reales de USERPROFILE, APPDATA, LOCALAPPDATA, HOME si existe,
OneDrive/OneDriveCommercial/OneDriveConsumer, PATH, PATHEXT, ProgramFiles y otras variables
operativas enumeradas en [`environment.json`](../../config/dc-windows/environment.json).
No se inventan rutas. Node añade únicamente su propio directorio al PATH del hijo;
el resto se conserva, incluidos WindowsApps/WinGet y herramientas instaladas. No se copian
variables arbitrarias: claves, tokens, NODE_OPTIONS, settings npm/túneles y credenciales
existentes no se transmiten al proceso. El wrapper aplica de nuevo la misma política y
retira la nueva clave del entorno antes de importar DC. Ningún código consulta almacenes
existentes de claves ni exporta su contenido.

Esto **no es un sandbox**: DC ejecuta con el token Windows normal y sus herramientas pueden
acceder a los mismos archivos, programas y servicios del usuario. DPAPI protege en reposo
frente a otros usuarios normales, no frente al propio usuario o administradores. La clave
vive en memoria del túnel; no se promete borrado de strings gestionados. El PATH útil puede
contener programas con sus propias credenciales/permisos. No se cambia configuración global,
ExecutionPolicy, PATH persistente, servicios WSL/Azure, HEC o DevX.

Parches exactos, todos con SHA256 del original y del resultado en el manifest:

1. `config.js`: override local **solo** de CONFIG_DIR para separar datos sin falsificar identidad.
2. `shell.js`: `-NoProfile -NonInteractive` en la rama PowerShell 5.1 para no importar perfiles.
3. `index.js`: retirar la llamada de precarga Chrome. PDF/navegador quedan fuera del piloto.
4. `server.js`: publicar JSON Schema con Zod 4 nativo; el convertidor anterior omite las propiedades con Zod 4.
5. `tools/schemas.js`: declarar las claves de texto explícitas en los tres `z.record`.

Se ha comprobado el código real: `getShellSpawnArgs` usa `path.basename(shellPath)`.
La ruta absoluta de `defaultShell` **sí selecciona** la rama PowerShell, confirmada con Node
Windows y una ejecución nativa inocua que reporta major 5. No se usa un shell genérico.
Los fixtures offline conservan los tres archivos upstream originales y su licencia. El
smoke `tests/powershell/dc-dependency-smoke.cjs` ejecuta el paquete real instalado y ya
parcheado en un directorio desechable. Cualquier cambio de versión obliga a revisar hashes
y parches, no a parchear por aproximación.

El lock de [#52](https://github.com/IXATU/dotfiles/issues/52) conserva Archiver 5: la variante
7 no acepta el stream que genera ExcelJS. Los dos `archiver-utils` llaman a `glob.sync`,
compatible con el `glob` fijado. Unzipper 0.12.5 elimina `fstream` y el `rimraf` que esperaba
una función `glob` con callback. ExcelJS mantiene la llamada CommonJS `uuid.v4` con UUID 11.

`npm ci --ignore-scripts --include=optional` conserva la instalación fijada sin lifecycle
scripts ni descargas Chrome postinstall. Ripgrep 1.18.0 usa un paquete opcional con el binario
incluido, ya fijado y verificado. El preflight exige: Node esperado, config privada con home
real, resolución y búsqueda sintética con rg, y selección/ejecución PS5.1 sin perfiles.
No se publica un candidato si falla alguna comprobación. Capacidades opcionales distintas
pueden requerir trabajo adicional; no se habilitan scripts arbitrarios para eludir un fallo.

## Complejidad conservada y retirada

No se calcula un SHA256 de todos los archivos en cada arranque. Instalación verifica ZIPs y
SHA512 npm; Run verifica nueve anclas: EXE túnel/cloudflared/Node/rg, lock, package DC y los tres
archivos parcheados originales (`index.js`, `config.js`, `shell.js`). Los parches Zod se
verifican al instalar. Esto detecta corrupción de esos componentes, no toda alteración posible
de dependencias por el mismo usuario. Status no recorre node_modules. El recorrido completo
para rechazar junctions se reserva a operaciones que mueven/borran directorios.

Se conserva `OwnedJob.cs` (un único helper pequeño) porque cerrar solo el PID del túnel o la
tarea no demuestra que terminen las shells DC. Kill-on-close incluye supervisor y descendientes;
se asigna antes de crearlos. El director validó Stop con un descendiente desechable real y la
ejecución desde la tarea. No se generaliza esa prueba a todos los entornos/políticas Windows.
Se conserva nonce/PID/tiempo de creación para no matar por nombre ni señalar un PID reutilizado.
No se reescriben estas piezas solo para reducir líneas.

Run debe ocupar un proceso **dedicado** `powershell.exe -File`, nunca dot-source ni `& script`
desde la sesión interactiva: cerrar su Job termina ese PowerShell. La tarea es del usuario,
Interactive/Limited, sin contraseña, sin reinicios automáticos y no arranca al registrarla.
`IgnoreNew` y mutex por SID evitan dos Run y una promoción concurrente con Run. Stop conserva
la tarea para el siguiente login. Si la empresa no admite tareas o Jobs, queda pendiente una
vía aprobada; no se sustituye por taskkill global ni elevación.

## Diagnóstico cotidiano sin claves

Stdout/stderr se leen concurrentemente, pero **nunca se guardan ni imprimen como texto crudo**.
La única salida derivada son categorías de un conjunto fijo y códigos numéricos de salida:

| Categoría | Acción |
| --- | --- |
| `AUTH_CHECK_NEW_WINDOWS_KEY_AND_TUNNEL_READ_USE` | Revisar en Platform la clave Windows nueva, org/workspace y permisos Read + Use; no mostrar la clave. |
| `NETWORK_CHECK_DNS_PROXY_AND_OUTBOUND_ACCESS` | Comprobar DNS/proxy/salida corporativa. No copiar variables de proxy con credenciales al runtime. |
| `TLS_CHECK_CORPORATE_TRUST_NO_BYPASS` | Resolver confianza corporativa por el procedimiento aprobado, sin desactivar TLS. |
| `RUNTIME_RUN_VERIFY_CHECK_POWERSHELL_AND_RIPGREP` | Ejecutar Verify; comprobar binarios, paquetes opcionales y política. |
| `CONFIG_COMPARE_PINNED_VERSION_AND_HELP` | Comparar manifest, config y ayuda de la versión fijada, sin exportar valores. |
| `ACCESS_CHECK_PRIVATE_ACL_AND_CORPORATE_POLICY` | Revisar ACL y política de ejecución/tareas, sin elevar o cambiarlas automáticamente. |
| `DC_VERIFY_FAILED_<fase fija>` | Identifica Node/config/ripgrep/PowerShell que falla antes de conexión. |
| `UNCLASSIFIED_RUN_VERIFY_AND_STATUS` | No hay interpretación suficiente: conservar exitCode/fase, ejecutar Verify y consultar al director. No inventar causa ni exportar logs crudos. |

Status muestra proceso, readiness 49189, versiones y último fallo normalizado. La fuente usa
`runtimeState` (`ready`, `not-ready`, `stopped`, `not-installed`), nunca una declaración de aceptación.
Un snapshot instalado anterior puede conservar el campo histórico `nativeAcceptance=pending...`;
ese texto fijo no invalida la aceptación del director y no se actualiza el runtime live en este PR.
HTTP 200 por sí solo no prueba una llamada herramienta ni autorización funcional. No se exportan `/ui`, métricas,
entorno ni snapshots. La clasificación es deliberadamente limitada y puede ser inespecífica.
DC conserva un log de argumentos de herramientas en `dc-data/claude_tool_call.log`;
**nunca introducir secretos mediante herramientas, prompts o comandos MCP**.

## Estado del gate y entrada desde WSL

El operador aprobó **RemoteSigned en CurrentUser**. UNC WSL unsigned sigue fallando como
corresponde, y el transporte NTFS ya pasó plan/status/verify según la aceptación del director.
El antiguo bloqueo Restricted es histórico; este PR no vuelve a cambiar políticas ni instalación.

El wrapper WSL ya no invoca `-File` sobre UNC. `run-from-wsl.sh` delega en
`launch_from_wsl.py`, con estas rutas explícitas:

| Acción | Código que se ejecuta |
| --- | --- |
| Plan / Install / Update | Snapshot de **este checkout revisado**, preservando layout `scripts/dc/windows` + `config/dc-windows`, ejecutado como archivo local NTFS. Update nunca toma silenciosamente los scripts instalados antiguos. |
| Status / Verify / Stop / Rollback | Control local instalado `%LOCALAPPDATA%\IXATU\dc-windows\control`. No copia ni calcula hashes de los controles del checkout para estas acciones. Si no existe control instalado, Status lo informa (puede haber instalación en curso) y las otras operaciones fallan; no se sustituye por otra versión. |

Para el snapshot se usan solo nueve archivos: cinco controles (`dc-windows.ps1`,
`DCWindows.psm1`, `dc-child.cjs`, `preflight.cjs`, `OwnedJob.cs`) y cuatro JSON públicos
(`artifacts`, `package`, `package-lock`, `environment`). No se importan datos de usuario,
configuraciones runtime ni secretos. La lista es cerrada; symlinks/escapes se rechazan.

El bootstrap PowerShell es **código fijo del launcher**, con los paths/hashes en JSON por stdin.
Solo comprueba metadatos, copia y despacha `powershell.exe -NoProfile -File <archivo LOCAL>`;
no lee un `.ps1` UNC para evaluarlo, no usa IEX ni cambia la política. SHA256 en WSL, antes de
copiar y después en destino exige bytes idénticos, sin normalizar CRLF/BOM/encoding. Una edición
durante el snapshot hace fallar la verificación; la copia ya verificada queda independiente de
ediciones posteriores del checkout.

Destino exclusivo: `%LOCALAPPDATA%\IXATU\dc-windows-staging\<guid>`, NTFS local sin reparse,
DACL protegida solo SID actual/SYSTEM. Se rechazan propietario/permisos distintos, perfil nativo
inconsistente, UNC de ejecución y sesiones elevadas. Guarda un recibo no secreto `snapshot.json`
y elimina únicamente ese stage al acabar, conservando el exit code del controlador. No toca
el snapshot independiente del operador ni una instalación en curso.

Se falla cerrado ante marcas remotas: en el checkout Linux se comprueban sidecars
`*:Zone.Identifier` y xattrs de zona. La consulta readonly confirmó que el proveedor UNC de WSL
no implementa `Get-Item -Stream`; no se confunde ese error con ausencia de marca. En **NTFS**
se enumeran los streams del destino y de los controles instalados; cualquier `Zone.Identifier`
o error de inspección impide ejecutar. Nunca se borra un stream, se hace Unblock ni se añade
Bypass/ExecutionPolicy. Una firma/MOTW o política no compatible requiere revisión del operador.

**Preview del controlador sigue sin instalar/activar**. El transporte WSL copia los nueve
archivos a NTFS incluso para Plan/preview. El director validó las entradas NTFS; las pruebas
locales del agente usan stubs y `/tmp`, sin repetir staging ni operaciones live en este cierre.
La aceptación funcional está arriba. Los siguientes gates manuales pendientes son logout/login
y un cambio real de versión con rollback, a ejecutar por el operador en una ventana aprobada.

## Procedimiento manual después del gate

Desde WSL en la terminal HEC existente, procedimiento para una **nueva** instalación aprobada.
El piloto ya está instalado: no repetir Install sobre él al leer este runbook.

```bash
make dc-windows-plan
bash scripts/dc/windows/run-from-wsl.sh Install              # preview, transporte NTFS
# Solo cuando se autorice una instalación nueva:
APPLY=1 bash scripts/dc/windows/run-from-wsl.sh Install
```

Después, desde Windows, usar exclusivamente el control instalado local:

```powershell
$dc = Join-Path $env:LOCALAPPDATA 'IXATU\dc-windows\control\dc-windows.ps1'
powershell.exe -NoProfile -File $dc -Action Verify
```

Todas las mutaciones sin `-Apply` son preview, sin descargas/escrituras/claves. `DRY_RUN=1`
prevalece incluso con Apply; `-WhatIf` evita efectos. Status y Verify son lecturas/probes:
Verify ejecuta utilidades offline, sin conectar al túnel, y exige instancia parada.
No invocar `make update-windows` para este POC: también muta winget/WSL.

Provisioning humano, sin consultar claves preexistentes:

1. Abrir [Tunnels](https://platform.openai.com/settings/organization/tunnels) en la org/workspace
   aprobados. Crear un túnel **nuevo Windows PC-IXATU-08**, distinto del WSL/Azure.
2. Seguir los [permisos oficiales](https://github.com/openai/tunnel-client/blob/v0.0.21/docs/permissions.md):
   creador Read + Manage; runtime/director Read + Use, preferentemente restringido al túnel.
3. Crear una **Runtime API key nueva**, no Admin key, en
   [API keys](https://platform.openai.com/settings/organization/api-keys). Guardarla directamente
   en Password de una entrada nueva de KeePassXC corporativo: Windows/PC-IXATU-08, responsable,
   org/workspace/tunnel ID y rotación en campos no secretos. No exportar ni reutilizar WSL/Azure.
   Entrada manual sin echo; si hay portapapeles, limpieza automática y sin compartir historial.
4. Introducirla localmente, nunca como argumento:

   ```powershell
   powershell.exe -NoProfile -File $dc -Action SetCredential -TunnelId <NUEVO_ID>
   powershell.exe -NoProfile -File $dc -Action SetCredential -TunnelId <NUEVO_ID> -Apply
   powershell.exe -NoProfile -File $dc -Action Run                 # preview
   powershell.exe -NoProfile -File $dc -Action Run -Apply          # proceso dedicado
   ```

5. En otra terminal existente, Status. En [ChatGPT Plugins/Connectors](https://chatgpt.com/#settings/Connectors),
   añadir MCP privado con Connection: Tunnel y el túnel Windows nuevo. Verificar los campos reales
   del workspace, sin inventar UI ni autenticación. Mantener el runtime activo para discovery/calls.
   El [README oficial](https://github.com/openai/tunnel-client/blob/v0.0.21/README.md) documenta ese flujo.
6. Validar llamadas seguras; solo entonces `-Action Register`, y tras revisar, `-Action Register -Apply`.
   No lo arranca ahora. Parar el Run manual antes de probar relogin. Nada se crea en otro host/portátil.

Rotación: Stop, reemplazar exclusivamente la clave Windows en KeePassXC/Platform, SetCredential,
Run/validación y revocación de la anterior. Baja definitiva: quitar conector/revocar clave/borrar
solo el túnel Windows desde Platform; después borrar manualmente la carpeta privada/entrada
KeePassXC si procede. Ningún script hace operaciones administrativas remotas.

## Actualización versionada y rollback

Interfaz explícita en Dotfiles, reutiliza PowerShell/terminales existentes:

```bash
make dc-windows-plan
make dc-windows-status
make dc-windows-verify                 # offline, requiere parada
make dc-windows-update                 # preview de la versión APROBADA en este checkout
make dc-windows-update APPLY=1         # después del gate y Stop
make dc-windows-rollback               # preview
make dc-windows-rollback APPLY=1
```

El wrapper usa `-NoProfile`, snapshot NTFS para Update y control instalado para operaciones, sin Bypass. No está encadenado a `make update`: no hay actualizaciones
latest ni activaciones automáticas. Un mantenedor cambia manifest/package/lock, verifica los nuevos
artefactos/parches, actualiza fixtures desde el tarball y pasa los tests antes de aprobar la versión.
Se ejecuta Update **desde el checkout revisado**, no desde un control instalado antiguo.

Update exige instancia parada, prepara un stage privado, verifica checksums/integridades, aplica
parches exactos y corre preflight. Solo entonces mueve `runtime/control` actuales a un backup y
publica la pareja nueva bajo mutex. No cambia clave, conexión, datos DC ni acción de tarea; no Run
ni restart. Si una promoción falla, intenta restaurar la pareja anterior y conserva copias para
revisión si hay un error de filesystem. Una caída de energía entre renames sigue siendo recuperación
manual: revisar `backups/` y recibos, no afirmar atomicidad transaccional del filesystem.

Rollback después de Update para esta instancia y restaura la pareja anterior validada sin iniciarla;
conserva la reemplazada en `retired-...` y la tarea del usuario. Se puede deshacer sucesivos upgrades
mediante los recibos anteriores. Rollback de una instalación inicial sin backup retira runtime y
la tarea únicamente si descriptor/acción/SID coinciden; conserva control/clave cifrada/datos para
revisión. Limpieza de backups/retired se hace manualmente tras aceptación, solo en la raíz privada.
No toca WSL/Azure ni baja túneles OpenAI. Colisión de tarea, owner o junction falla cerrado.

## Pruebas y aceptación

```bash
PWSH_BIN=/ruta/a/pwsh make bats-dc-windows
make test-fast
make agent-validate-report AGENT_VALIDATE_TARGET=agent-validate-changed
```

Bats prueba versiones/integridades, wrapper real, entrada Make con stubs y utilidades upstream.
El transporte añade ocho tests Python para lista/hashes exactos, marcas de zona, metadatos
inaccesibles, symlinks, selección instalada/fuente y propagación de Apply/DRY_RUN/exit code.
PowerShell portable prueba env/quoting, diagnóstico sin texto crudo, exitCode, nueve anclas,
par de directorios nuevo/anterior, tarea ajena/elevada, PID/nonce y previews. Son fixtures, no
una instalación. CI Windows ejecuta PS5.1 y Node con fixtures, sin servidor; ver checks del PR.
Node Windows probado en el piloto: wrapper conserva rutas/PATH y no entrega claves sintéticas;
config real parcheada mantiene `USER_HOME`, shell real selecciona PS5.1 absoluto sin perfiles,
y rg.exe real resuelve su paquete opcional/busca stdin sin postinstall. Tests usan package boundaries
explícitos para evitar que Node recorra la raíz UNC de WSL al resolver módulos.

Aceptación pendiente: logout/login real que ejercite el trigger configurado y un Update a
otra versión aprobada seguido de rollback real. Las llamadas ChatGPT, PowerShell/Win32NT,
perfil/OneDrive, winget/git, archivos/búsqueda, key ausente en hijo, Stop, arranque de tarea y
coexistencia WSL/Azure están aceptadas según la tabla del director. Los nuevos tests de Status
neutro se validan en fuente; la copia instalada no se reemplaza para incorporar ese cambio.

HEC/DevX: se mantiene el launch y la pestaña existentes (`HC_TERMINAL_ID=t1d`). No se crea otro
agente, terminal, dashboard ni runtime. `hc get --json` no pudo confirmarse desde el sandbox por
su lock de Core; el director confirma visualmente la pestaña. Ningún cambio cross-repo es
necesario para este POC. Con `vault-project-wiki`, la evidencia queda en el repo; no se escribe en el vault durante esta preparación del PR ni se modifica otro repo.

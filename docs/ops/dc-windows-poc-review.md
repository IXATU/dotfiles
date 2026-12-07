# Revisión director — DC Windows nativo, dotfiles #49

Fecha: 2026-12-07. Modo BUILD. **Aceptación funcional nativa PASS comunicada por el director**.
[Runbook, fuentes y operación](dc-windows.md). Este cierre modifica fuentes/docs, prepara commits
revisables y un PR manual a main. No ejecuta operaciones sobre el runtime Windows instalado,
secretos, WSL/Azure u otros repos; no habilita merge ni release. Sesión HEC heredada `t1d`.

## Evidencia nativa del operador/director

| Comprobación | Resultado comunicado |
| --- | --- |
| Runtime privado instalado | PASS en PC-IXATU-08; snapshot revisado y 51 assertions PS5.1. |
| Entrada WSL por NTFS | `make dc-windows-plan`, `status`, `verify`: PASS. |
| ChatGPT DC Windows real | PowerShell Win32NT, perfil/OneDrive y winget/git: PASS. |
| Separación de clave | Runtime key ausente del entorno del hijo DC; ningún valor se incluye en el informe. |
| Archivo Windows nativo | Escritura, lectura, búsqueda y cleanup: PASS. |
| Stop y descendientes | Terminó un descendiente desechable del piloto. |
| Tarea programada | Limited/Interactive registrada y arrancada; ChatGPT reconectó, HTTP 200. |
| Coexistencia | DC WSL 49187 y Azure 49188: HTTP 200. |

Esta evidencia procede del director, no de nuevas llamadas live del agente. RemoteSigned
CurrentUser fue aprobado por el operador; no se cambia aquí. El bloqueo UNC unsigned era
esperado y se resuelve mediante snapshot NTFS local de bytes/hashes revisados.

**Pendientes explícitos:** logout/login real (trigger configurado, ciclo no ejecutado) y un
cambio real de versión con Update/rollback. Los fixtures de promoción no sustituyen esa prueba.
No se extiende aceptación a PC-IXATU-09. El PR no debe presentar esas pruebas como completadas.

## Preferencia cotidiana y decisiones de diseño

| Decisión | Justificación / estado |
| --- | --- |
| Dos DC locales preferidos | DC WSL para Linux; DC Windows para PowerShell, perfil/OneDrive y herramientas Windows. Remote Desktop Commander oficial es fallback explícito si falta el local adecuado. Sin router, failover automático ni dashboard nuevo. |
| Rutas y PATH Windows reales | Conserva USERPROFILE/APPDATA/LOCALAPPDATA/HOME/OneDrive/PATH/PATHEXT. Lista permitida compartida PS/Node; variables de auth arbitrarias y nueva runtime key no pasan a DC. No es un sandbox. |
| Config propia | Parche exacto de una línea en CONFIG_DIR; `dc-data/` no altera USER_HOME. DC 0.3.5 no ofrece ese override upstream. |
| PowerShell absoluto | `path.basename` selecciona la rama correcta. Parche `-NoProfile -NonInteractive`, verificado con upstream real y ejecución nativa inocua. |
| Ripgrep diario | Paquete opcional Windows 1.18.0 fijado con SHA512; búsqueda con rg.exe real PASS sin postinstall. `npm ci --ignore-scripts --include=optional`. |
| Integridad acotada | ZIP SHA256/npm SHA512 al instalar, nueve anclas críticas al arrancar. Sin inventario completo de node_modules en Run/Status. |
| Job + nonce | Helper C# de 46 líneas para descendientes; PID/creación/nonce evita matar por nombre o PID reutilizado. Stop y arranque de tarea aceptados en el piloto; no es aislamiento frente al mismo usuario. |
| Tres parches upstream | Config privada, PS sin perfil y retirada de warmup Chrome. Original/resultante verificados; fixtures originales MIT. PDF/navegador no entran en el piloto. |
| Diagnóstico sin texto crudo | Categorías fijas y exitCode/fase/timestamp; no persiste/imprime texto upstream. El log de argumentos propio de DC sigue privado: no introducir secretos por herramientas. |
| Update versionado | Explícito desde checkout aprobado, instancia parada, stage/preflight antes de promover runtime/control, backup y rollback sin restart. No encadenado a make update; cambio real de versión/rollback aún pendiente. |
| Status neutro | Sustituye el campo fijo `nativeAcceptance=pending...` por `runtimeState`: ready/not-ready/stopped/not-installed. No certifica aceptación; esta queda documentada por el director. Cambio **solo de fuente**, sin actualizar la copia instalada. |

## Transporte WSL revisado

- Plan/Install/Update: snapshot cerrado de nueve controles/config públicos del checkout elegido;
  SHA256 exacto antes/después, layout preservado y staging NTFS por usuario con DACL SID/SYSTEM.
- Status/Verify/Stop/Rollback: control instalado local; no copia ni hashea controles del checkout.
  Sin control instalado, Status informa ausencia/instalación en curso y las otras operaciones fallan.
- Fuente WSL: rechaza symlinks, escapes, sidecars Zone.Identifier y xattrs de zona. Su proveedor
  UNC no implementa enumeración de streams; en NTFS se exige inspección de owner/ACL/streams.
  Cualquier marca o error impide ejecutar, sin Unblock ni cambios de ExecutionPolicy.
- Bootstrap fijo por `-Command`, paths/hashes solo JSON stdin; no evalúa contenido de `.ps1` UNC.
  Ejecuta `-File` local bajo la política vigente, conserva exitCode y limpia solo su stage.
- El director confirmó plan/status/verify por NTFS. Este cierre no repite staging o acciones live.

## Validación de fuentes y gate

| Comprobación | Evidencia |
| --- | --- |
| Bats DC Windows | 6/6 PASS tras cambiar Status: lock, entorno, Make/stubs, transporte, upstream real y fixtures PS. |
| Transporte Python | 8/8 PASS: lista/hashes exactos, marcas de zona, metadatos inaccesibles, symlinks, routing instalado/fuente y Apply/DRY_RUN/exit code. |
| Fixtures PS portables | Snapshot nativo aceptado: 51 assertions; fuente del PR: **55/55 PASS** portables, incluidos cuatro casos de runtimeState neutro. No se aplica al host. |
| Fixtures upstream / Node Windows | PASS previo: config privada con USER_HOME real, PS5.1 absoluto sin perfiles y rg.exe real con búsqueda sintética. No ejecuta el entrypoint MCP. |
| Fixtures ajenos corregidos | install-node-stack 15/15; ai-cursor-check 25/25. Solo tests: expectativa textual existente y paths aislados en /tmp, sin cambiar instaladores/checker productivo. |
| test-fast | PASS completo en el cierre previo después del aislamiento de fixtures. |
| Gate focalizado y CI | **PASS** gate focalizado + gitleaks y **PASS `make test-ci`** local antes del PR. Resultados/enlaces de CI remota se reportan en PR/chat; OSV online no forma parte del gate por defecto. |
| Higiene | diff --check, shellcheck/shfmt focalizados, actionlint, ruff E4/E7/E9/F y gitleaks. Sin valores de claves ni binarios/runtime host añadidos. |

Los tests de soft-path mantienen la rama léxica `/mnt/` con `/mnt/../tmp/...` y verifican con
realpath que resuelve dentro del temporal. Se elimina también el borrado host del fixture vecino
de path ausente. No cambia scripts/ai-cursor-check.sh. Tests/stubs no arrancan DC, tareas o túneles.

GitNexus: el índice MCP observado estaba 49 commits atrasado y sin índice propio en el worktree;
símbolos PowerShell nuevos no encontrados. No refresh. Fallback manual con callers limitados al
controlador/tests y Make opt-in. Detect-changes obligatorio antes de cada commit, sin interpretar
cero símbolos como prueba completa para archivos nuevos.

## Revisión y publicación

Los commits separan fixes de fixtures, metadata/lock/fixtures upstream, controlador, transporte,
pruebas y docs para facilitar revisión. El lockfile grande es metadata generada, no otro framework.
La base observada es main; no se usa git feat/git rel porque pueden integrar/mergear. El PR se
vincula a #49 y conserva visibles los dos pendientes nativos; no habilita auto-merge ni release.

Runtime, credencial, tarea y conectores live permanecen tal como los validó el operador. Una caída
entre renames sigue siendo recuperación manual, no transacción filesystem. DPAPI/env/Job no son
sandbox frente al usuario o administradores. HEC/DevX se reutilizan sin otro launch/Core/tab, y no
se escribe en el vault ni en otro repo durante esta preparación del PR.

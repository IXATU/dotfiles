# WSL y HEC — recuperacion de capacidad

## Perfil local de referencia (equipo de 32 GB / 12 CPU logicas)

Incidente del 10/12/2026: 725 MiB disponibles, swap 4 GiB agotada, error de conectividad WSL y `herdr.exec: 16 execs are running already`. No se ha certificado un OOM concreto ni una causa unica. El limite de exec del panel no es un limite de agentes.

Configuracion local de Windows, `%USERPROFILE%/.wslconfig`, con copia previa y conservando cualquier otra opcion del operador:

```ini
[wsl2]
memory=18GB
processors=10
swap=8GB
debugConsole=true

[experimental]
autoMemoryReclaim=gradual
```

Es una referencia medida, no un perfil universal ni un apply automatico. Windows mantiene su archivo de paginacion administrado. No aumentar el limite WSL sin comprobar memoria del host. Para aplicar cambios, guardar trabajo, detener Docker/WSL en ventana coordinada y ejecutar `wsl --shutdown` desde Windows. Reabrir Ubuntu y comprobar `free -h`, `swapon --show`, `nproc`, `cat /proc/pressure/memory`, `df -h / /tmp`, servicios MCP y Docker. Ante WSL bloqueado, usar el conector Windows independiente; conservar worktrees y no usar `wsl --unregister`.

## Mantenimiento KISS

- Medir `MemAvailable`, swap y PSI, no confundir cache de Linux con RAM irrecuperable. Con menos de 2 GiB disponibles o swap casi llena, no lanzar otro implementador. Entre 2 y 4 GiB, revisar carga y tambien RAM de Windows. Son avisos de capacidad, no limites fijos de agentes.
- `npm cache clean --force` borra la cache de descargas, no dependencias instaladas; usar solo cuando el espacio recuperable lo justifique. `uv cache prune --offline` conserva entradas utiles y respeta locks; si espera a un proceso residente, cancelar, no forzar. No vaciar entornos virtuales, historiales de agentes, worktrees ni volumenes Docker.
- Diferenciar espacio liberado dentro de Linux del tamano fisico del VHDX en Windows. Para compactar, identificar el VHDX exacto de Ubuntu, disponer de backup, descartar bloques libres con `sudo fstrim -v /` desde una terminal autorizada, cerrar Herdr y Docker Desktop, guardar trabajo y ejecutar `wsl --shutdown`. Verificar distribuciones detenidas y VHDX separado; un operador elevado puede usar DiskPart `select vdisk file="RUTA_REAL_EXT4.VHDX"`, `detail vdisk`, `compact vdisk`, `exit`. No usar `clean`, `format` ni `unregister`. No automatizar este proceso durante la jornada. Ver [compact vdisk](https://learn.microsoft.com/windows-server/administration/windows-commands/compact-vdisk).
- El timer fstrim puede estar habilitado pero inactivo por `ConditionVirtualization=!container`; comprobar estado real antes de asumir TRIM automatico.

## HEC: reducir fan-out observacional

Pipelines hacia consultas paralelas anidadas por space, proyecto, rama y entorno. El parche limita a dos proyectos/espacios por lote, serializa operaciones dentro de cada uno y las consultas de entornos GitHub, define timeouts de 5 s local/12 s GitHub, y relaja el sondeo a 30 s activo/120 s en reposo. Guarda local de refresco en curso y lease 180 s. No cambia autonomia, autenticacion, permisos ni Core. No garantiza un limite global de todos los mods ni resuelve por si solo todos los fallos de WSL.

Validacion de fuente fijada `c1c09808be6982413695fa24c65f688d3e49dcbc`: aplicar `config/herdr/capacity/patches/pipelines-capacity.patch` en copia desechable y ejecutar `node tests/fixtures/herdr-pipelines-pressure.mjs /ruta/fuente-parcheada` desde Dotfiles. Fixture: 8 spaces WSL, 1 Windows excluido, 56 operaciones simuladas con maximo 2 concurrentes; 6 entornos GitHub con maximo 1 por proyecto. No usa credenciales ni red.

Aplicar en live solo siguiendo [HERDR_NATIVE.md](HERDR_NATIVE.md), con App cerrada, preview, backup y validacion posterior de Git Graph, Pipelines, cuotas y agentes. Si persiste `16 execs`, medir los demas mods antes de cambiar el limite de Core.

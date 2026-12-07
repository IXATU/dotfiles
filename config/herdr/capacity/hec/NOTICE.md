# IXATU HEC adaptation

Modified from WorkstationKit v1.2.0 (PR 27), Apache-2.0, commit
`b843e91b96e22bb07232824bf8fd8c5e8d50c105`. See LICENSE-WSK,
NOTICE-WSK and reference.json. Preserve these notices with the payload.
Upstream mod sources and their licenses are pinned in ../sources.json.

Changes: nine canonical choices; Capacity uses existing IXATU quota and native
agents. T3 uses standalone Inbox without its Home-space controller, plus a
Core-based attention strip. Metro uses native controls and a native-model
Overview adapter. Mission uses bounded gh read commands, with no custom
auth/backend. Health retains the upstream procfs parser and adds read-only
Windows, disk, Docker and connector diagnostics; no service or task changes.
Knowledge lists regular committed documentation blobs and excludes secret-like
paths; it never opens working-tree files. Power Tools keeps upstream graphs,
uses only WSL Claude/Codex metadata, disables persistent usage history, removes
Docker collection and remote script transfer, and allows editor/search remote
saves only to the same host's registered WSL machine. The cost caption is an
API equivalent estimate using pinned upstream rates, not invoiced spend. An
unpriced auto-review model stays unpriced. Cursor quota/availability remains in
ixatu-quota; Cursor token-history graphs are unavailable.

DevXKit PR 66 (Apache-2.0) is ownership context only: portable launch/evidence
belongs to DevX; the profile belongs here. No DevXKit commands or code are
ported. DevX v0.6.1 has no CI observe command. Local CI is explicitly unavailable
until an existing, reviewed evidence source is supplied. No probe runs CI.

The approved profile can be staged or explicitly applied with backup. Power
Tools uses the native active tab for its shell and vertical tool splits.

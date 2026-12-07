# Pinned upstream fixtures

Unmodified `dist/config.js`, `dist/index.js`, `dist/utils/shell.js` from the official
`@wonderwhy-er/desktop-commander@0.3.5` npm tarball. MIT license retained here.
Original SHA256 and replacements are recorded in `config/dc-windows/artifacts.json`;
tarball SHA512 is fixed in the manifest and package-lock. No credentials or host data.

These are test input, not a second runtime. Tests check the original hashes, apply
the exact production replacements and import only config/shell utilities. The MCP
entrypoint is never imported. A version bump must replace these fixtures from the
verified tarball and re-review the patches.

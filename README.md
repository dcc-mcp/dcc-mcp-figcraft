# DCC-MCP FigCraft

Independent Core-backed adapter for a small static design workflow in the
official FigCraft MCP engine. This is a private `0.1.0.dev0` review candidate;
native qualification is pending. Existing Figma and Penpot adapters/services
have separate owners and are not dependencies of this package.

Python>=3.10 uses DCC-MCP Core>=0.22.2,<0.23 and the official MCP Python SDK. Python 3.7 compatibility remains an organization-wide constraint for the shared Core line; this independent adapter explicitly requires Python 3.10 or newer.
The upstream application remains Rust. Reuse a suitable DCC-MCP Runtime when
deploying this external adapter; it does not install an interpreter/framework
inside FigCraft or create an aggregate Craft runtime.

## Reviewed surface

One owned stdio CLI runs with `mcp --no-system-fonts`, private HOME/XDG folders
and its own explicit automation read/write roots. The genuine native catalog
and schemas are read at runtime with bounded discovery and no external schema
retrieval. Only six operations are executable: `inspect_document`, `get_node`,
`create_node`, `open_file`, `save_file`, `export`. Core provides readiness,
HTTP/Skills lifecycle and the execution bridge. No GUI/desktop attachment,
generic command/batch/code, plug-in, remote collaboration, external image or
prototype surface is exposed.

The initial static profile admits one page, at most32 authored layers, top-level
frames and solid rectangles/fixed Inter Regular ASCII text inside them. Positions
and sizes are integers up to1024 units; text is at most256 characters. Export
selects one owned frame as SVG/PNG/PDF at scale0.25–2. Every save/export uses a
new simple basename and preserves existing outputs. Native raw results remain
available on failed postconditions; a failed write/readback, unknown outcome or
lost peer revokes reuse without restarting/replaying it.

Native `.figcraft` is ZIP containing `document.json` and optional previews/assets.
Inputs must pass a bounded, closed static ZIP/JSON profile. The original native
file is retained; only validated document data is repacked into a deterministic
native snapshot for a fresh process. Thumbnails/images/history/branches/libraries,
prototype links, rich linked text and unknown fields are not forwarded. This
preserves the reviewed editable document, not ZIP byte identity. Experimental
`.fig` interchange and Figma binary compatibility are not claimed.

## Install and control path

Use the official DCCMCP CLI as the standard installation and control path for
agent workflows. The installer provides `dccmcp`; older installations may also
expose `dcc-mcp-cli` as a compatibility alias.

```sh
# Linux/macOS: download and review the official installer
curl -fL https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-cli/main/scripts/install-cli.sh -o install-cli.sh
sh ./install-cli.sh

# Windows PowerShell: download and review the official installer
Invoke-WebRequest https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-cli/main/scripts/install-cli.ps1 -OutFile .\install-cli.ps1
& .\install-cli.ps1
```

Keep the installed CLI current and confirm the runtime before operating this
adapter:

```sh
dccmcp update check
dccmcp update apply
dccmcp doctor
```

`update apply` stages the next CLI launch; it does not replace a running
`dcc-mcp-server`. This adapter remains an independently maintained, unreleased
candidate. Do not install it through a marketplace source or treat this section
as a production release announcement.

## Run

Install the adapter in an approved Runtime and explicitly select an official CLI:

```sh
dcc-mcp-figcraft doctor --cli /operator-owned/figcraft-cli
dcc-mcp-figcraft serve --cli /operator-owned/figcraft-cli \
  --workspace /operator-owned/new-case
```

`doctor` checks location only. CLI resolution uses an explicit path, `FIGCRAFT_CLI`,
PATH, then bounded optional Launcher/platform hints. An invalid explicit setting
fails closed. Location hints neither authenticate nor install a runtime.
`serve --input original.figcraft=/operator-owned/project.figcraft` admits an
explicit project snapshot. Saves/exports never accept arbitrary OS paths.

Mutations require actual POSIX descriptor-relative no-follow/create-new support;
Windows native mutations intentionally fail closed. Automation roots are upstream
access policies, not an operating-system sandbox against concurrent processes.

## Qualification and license

The initial qualification target is official FigCraft v0.10.0, exact source
`80f916326fb94f3a88cb24e64f396f564a0ebc06`. Source, license, release archive and
CLI hashes are recorded in `docs/runtime-qualification.json`. Newer v0.11.2 was
observed and is not qualified by this pin. Tests use explicit fake children and
real Core/SDK plumbing; only a separate audited Linux native CI can establish
actual save, fresh reopen, SVG/PNG/PDF and independent geometry/pixel/text results.

Adapter code and original acceptance artwork are MIT licensed. Official root
licenses/NOTICE remain under `docs/upstream`. Embedded release fonts, components,
certificate lists and trademarks retain separate terms. No vendor runtime/font
is shipped and no general free-redistribution clearance is asserted. No PyPI
publisher/credentials, upload, release workflow/tag, merge or public visibility
change is created by this implementation.

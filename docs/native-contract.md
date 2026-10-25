# Original Orbit interoperability qualification

This is an original MIT-licensed static calibration card, not a final promotional
work or a Figma `.fig` compatibility test. Before running any vendor, the case
declares one white 256×160 frame at page (32,48), blue `#204080` rectangle
(16,16,80,64), orange `#e08020` rectangle (144,24,80,80), and `ORBIT / 01` in
fixed Inter Regular16 text at (16,120,224,24), fill `#202020`. Child coordinates
are relative to the frame. There are no source images, strokes, effects,
external fonts, links, remote content, plugins or prototype actions.

## Native ownership and save/reopen

The opt-in Linux case starts the independent Core server, loads its packaged
typed Skill, discovers the actual Core projection and native schemas and makes
11 creation/inspection/save/export calls through genuine Core HTTP MCP and the
official SDK. It closes that exact SDK owner, confirms its direct native child
PID/start-ticks and Core listener exited, then starts a distinct owned process
for seven open/inspection/save/export calls. `/proc` reads are limited to this
Python process's direct children and match both exact CLI executable and unique
private working directory; no shared host is enumerated or killed.

Inputs are the original native `.figcraft` ZIP from the first save, admitted by
the closed static-document profile and repacked as a deterministic document-only
snapshot. The original bytes stay available as a separate artifact. This proves
editable document-data preservation, not ZIP byte identity. Every output has a
fresh name and an exact published receipt. Raw Core/native responses, primary
errors and separate cleanup errors are retained even on failure. No write is
replayed and no lost process is replaced automatically.

## Independent oracles fixed before execution

- Native JSON: independent ZIP/JSON parsing checks exactly one page/four named
  layers, relative geometry, translation transforms, parent graph, literal
  colors within1e-6, fixed text and size. The admission parser is not its oracle.
- PNG: Pillow decodes256×160 fully opaque RGBA. Every solid interior/background
  calibration pixel outside a one-pixel rectangle edge and the declared text
  region must agree within one8-bit channel step. The title region must have
  at least30 ink pixels. Every decoded RGBA pixel of the fresh export must equal
  the original export exactly. Geometry/color tolerances do not expand on failure.
- SVG: an independent XML/straight-path/affine reader verifies viewBox0,0,256,160,
  both colored rectangle bounds within1e-6 and literal editable `ORBIT / 01` text.
- PDF: independent pypdf strict parsing requires one unencrypted256×160-point
  page (one point per upstream document pixel), normal page units/rotation, no
  annotations or raster fallback images and independently extracted original text.
  Subset font embedding is performed by the official exporter under its component
  terms; this adapter does not bundle fonts.

## Core and existing PdfCraft consumer

Core AssetSync publishes the fresh native PNG and vector PDF as revision1,
checks stale-revision conflict without head changes, verifies path-free manifests
and materializes exact digests into a new owned consumer directory. Actual
consumption is a separate native CI step, not inferred from materialization.

The existing public `dcc-mcp/dcc-mcp-pdfcraft` adapter is pinned to
`60374134f3d1fcd0365c79b867291f537671654b`, rather than the retained historical
local `efc97e...` qualification checkout. The official PdfCraft v0.13.0 CLI remains
the already qualified hash `2283260f...`; source/license/archive/checksum/CLI
receipts are pinned separately. The existing Core `execute_pdfcraft_batch` owns
one fresh headless process for `doc_open`, `doc_info`, `page_render` at72dpi and
`doc_close`. Its actual page dimensions, absence of active payload/repairs,
new render receipt, unchanged input copies and independent PNG calibration oracle
must pass. No cross-batch document id reuse, browser, GUI or direct vendor command
bypass is used. This private candidate neither modifies nor publishes the public
consumer repository.

## Reproduce only in an authorized Linux qualification environment

The CI workflow installs Python packages into the runner, fetches the audited
CLIs through `gh`, never installs an editor or changes a shared Runtime and
uploads both reports/raw calls/artifacts on success or failure. Local unit tests
use explicit protocol fixtures; they do not prove native execution. Windows file
mutations intentionally fail closed until independently qualified. Latest official
FigCraft v0.11.2 was observed; this first candidate qualifies only v0.10.0.

All adapter/native surfaces remain local/trusted-operator tools. Upstream
automation roots and the reviewed profile are application policies rather than
an OS sandbox against a malicious binary or concurrent filesystem administrator.

---
name: figcraft-core
description: Discover official FigCraft MCP schemas and author a bounded static frame/rectangle/text design with native save/reopen and SVG/PNG/PDF export.
metadata:
  dcc-mcp:
    dcc: figcraft
    layer: application
    version: "0.1.0.dev0"
    requires_in_process: true
    tools: tools.yaml
    tags: [design, pipeline]
    search-hint: "FigCraft static frame rectangle text native .figcraft SVG PNG PDF; separate from Figma and Penpot"
---

Use this Skill only in its selected FigCraft standalone Core service. It owns
one fresh official native CLI with --no-system-fonts, a private HOME and its
own explicit read/write roots. No GUI, existing host or remote session is used.

Discover native_tools and native_describe before native_call. Six native
operations are admitted: inspect_document, get_node, create_node, save_file,
open_file and export. There is no run_command, batch, pointer/key, plug-in,
collaboration or code escape hatch. Full discovery does not grant execution.

Create only integer-sized top-level frames and solid rectangles/fixed Inter
Regular ASCII text inside them. Geometry is bounded to1024 units, text to256
characters and the document to32 layers plus one page. New shapes must remain
inside their frame. Inspect actual layer IDs/geometry/text before using them.
Paths are logical basenames; saves/exports are always create-new. Export selects
one owned frame, scale0.25–2, in matching SVG/PNG/PDF format; SVG retains text.

Operator-selected .figcraft inputs must pass the complete bounded static native
ZIP/JSON profile. The original file is retained, but the native process receives
a canonical document-only .figcraft snapshot. Preview, image, history, branch,
library, prototype and linked text payloads are not forwarded. This validates
editable document data, not source ZIP byte identity or .fig/Figma compatibility.
Open an admitted snapshot only in a fresh untouched owned process.

Mutations require POSIX no-follow/create-new support. Windows native mutations
are unavailable. Official roots are not an OS sandbox. Completed mutating native
errors and failed readback/publication revoke reuse; timeout/EOF outcomes are
unknown. Keep raw results and never replay edits.

Use Core asset revisions for handoffs. Materialization alone does not prove a
consumer imported the file. Independent geometry/pixels/text and fresh native
reopen are separate checks; desktop, prototype, image and general format parity
remain unqualified by this static workflow.

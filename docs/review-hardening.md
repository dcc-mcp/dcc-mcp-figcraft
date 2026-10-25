# Pre-native review regressions

All of these cases use inert data and explicit fake peers, with zero vendor or
GUI processes. The original Orbit geometry, signal, color and pixel tolerances
remain unchanged. Their purpose is to make a later actual native result
meaningful rather than counting unit tests as native qualification.

1. UTF-16 DTD/entity data bypassed the original byte scan. SVG admission now
   accepts the official UTF-8 output only, refuses NULs/declarations/entities,
   closes the attribute set and rejects CSS escapes. The only admitted style is
   the official static `isolation:isolate`; escaped external URLs are rejected.
2. A controlled replacement after validation caused the old pathname publisher
   to publish different bytes. Product validation now passes its immutable
   snapshot directly to no-follow/create-new publication. Both injected and
   actual POSIX file tests verify the published digest equals the admitted
   digest even when the private native filename has changed.
3. Simultaneous handshake/construction/stop and cleanup failures replaced the
   primary exception. The same primary object is now re-raised and cleanup is
   recorded separately, including on constructor failures without a returned
   instance. Qualification error receipts retain these attached diagnostics.
4. A valid logical input named `admitted-0.figcraft` collided with the fixed
   internal snapshot name. Snapshot names now use independent nonces and bounded
   exclusive creation. A regression forces the first nonce to collide with the
   input, verifies a fresh second name and preserves the original input.
5. After native SDK close, the harness checks only its direct-child ownership
   set. It never reads executable/cwd/stat metadata of a released, possibly
   reused PID. Fresh process birth/executable/workspace identity is captured
   while the native process is still an owned direct child.

The first full Windows fixture run also had one initialization-time failure in
the concurrent SDK fixture. Its original request log was retained; the directed
same-timeout rerun and the subsequent complete suite passed. No native success,
oracle tolerance increase or runtime repair is inferred from that fixture rerun.

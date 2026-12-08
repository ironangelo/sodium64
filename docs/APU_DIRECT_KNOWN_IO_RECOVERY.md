# Direct I/O candidate recovery — 2026-12-08

This recovery branch preserves the observed source and proof work after the local execution environment went offline. It is not a recreation of the original Git commit identity.

Base: `887eb29549031f755e43b41c64f2cb1a481c7f46`. The prior local runtime commit was `4314df42343780f77014d2b89ef04bd8eab15fa7`; the prior final proof/docs commit was `f939d17c16c53448b2da6bb19bd7cfb4c4c02ead`. Both were observed before the disconnect. No original final blob/tree digest was recorded.

Existing files are recovered from the exact base through the observed edits. The new proof is reconstructed from its complete initial 295-line read and every subsequently applied patch, including the raw ELF control comparison. The reconstructed final file has 415 lines; its `previous = generic_control(...)` line is 392, matching an independent final review read. Independent review and fresh CI must qualify this recovery; earlier local PASS results are historical observations, not new CI executions.

Expected original candidate ELF SHA-256 values are `685fc2c166217906269bd9a15839e2a014af5f9beca4231b95c7872b259fd158` (normal) and `c7c0ce329220ef0c2cf0e9fa0efeb28c7e3bc8ffa2f787edc104f889ff2b99c9` (REMOTE). Comparing freshly built CI artifacts to these identities establishes whether recovered runtime matches the measured artifacts. Full original commit/tree identity is not claimed.

The DKC value screen reported 1287 VI for master, 1284 for the matched-layout generic control and 1283 for the candidate, with strict endpoint checks passing. The isolated dispatch contribution is one VI, about 0.077882 percent. UMK3's planned comparison did not start before the environment went offline. No new runtime is merged, no performance gate is closed, and no native N64 FPS is established.

Generated evidence receipts restored afterward must explicitly identify themselves as reconstructed from observed outputs, rather than claiming original file-byte identity. Commercial game inputs, captures and private paths are excluded.

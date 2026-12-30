---
name: ferelix-visual-qa
description: Capture, compare and investigate Ferelix desktop, mobile Web, Android phone and TV visuals or navigation regressions. Use for UI evidence and reference updates.
---

Follow [visual verification](../../../design/verification.md) from the repository root. Read the corresponding [screen entry](../../../design/screens/README.md).

- Run the fixture-backed capture for affected profiles. Use the temporary emulator scripts. Never deploy a test build to an existing device. Keep fixtures independent of user credentials and media.
- Inspect images at actual size, including caption clipping, progress and watched state, focus border and restoration, translations and safe areas. Compare semantic results across clients and image differences within one profile.
- For uncovered states, add an example or capture focused evidence separately. A screenshot cannot verify D-pad order, seeking, touch or playback. Pair it with a focused interaction check.
- Investigate a difference before accepting it. Check fixture, font, API level, incomplete artwork and animation. Update only reviewed images for intended changes and rerun. Preserve the comparison for review. Name missing evidence explicitly.

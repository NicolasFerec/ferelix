---
name: ferelix-design
description: Design or review Ferelix screens, native interactions, themes and shared components on desktop, touch and TV. Use for layout, states, copy and accessibility changes.
---

Read [the screen guide](../../../design/screens/README.md) for the affected surface and inspect its reference images. Follow [poster anatomy](../../../design/components/poster.md) for cards or [controls](../../../design/components/controls.md) for menus and playback. Trace the existing component before introducing a variant.

- Resolve hierarchy, actions, fallback artwork and loading, empty, failed, missing and selected states before choosing dimensions. Keep equivalent content and labels in English and French.
- Use [shared tokens](../../../design/foundations/tokens.json). Map shared changes to the generator and run `pnpm design:generate` from the root after `nvm use`. Preserve theme semantics and document any new platform override.
- Consult [desktop](../../../design/platforms/desktop.md), [touch](../../../design/platforms/touch.md) and [TV](../../../design/platforms/tv.md) as applicable. Include optimized grid captions when changing a shelf poster. Check the interaction target independently from its focus decoration.
- Report material design decisions and evidence for each affected profile. Preserve intentional native adaptations.

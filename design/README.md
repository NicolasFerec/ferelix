# Ferelix interfaces

Start with the [client matrix](../specs/coverage.md) and [audit](../specs/audit.md). One product decision should have one owner. The server resolves viewing state, continuation and track preferences. Clients express those decisions through platform controls. Keep the visual hierarchy, title identity, localized meaning and resulting action aligned.

| Resource | Use |
| --- | --- |
| [Tokens](foundations/tokens.json) | Palette, spacing, typography, radius and motion |
| [Posters and shelves](components/poster.md) | Cards, progress, artwork, focus and selection |
| [Actions and player controls](components/controls.md) | Buttons, menus, errors and transport |
| [Screen guide](screens/README.md) | Layout, states and references by screen |
| [Desktop](platforms/desktop.md) · [Touch](platforms/touch.md) · [TV](platforms/tv.md) | Input, focus and navigation rules |
| [Verification](verification.md) | Shared tests, emulator setup and visual review |

## Foundations

Use the blue primary scale for actions. 600 is the filled action and 500 the progress fill. Keep the dark background behind artwork. Preserve stronger muted text and focus contrast on Android. Web surfaces use the surface, raised and outline roles. Reserve white for high emphasis, muted for metadata and an explicit text or icon cue alongside status color.

Edit the JSON and run `pnpm design:generate` at the repository root. Commit all generated files and the matrix output. Web TV uses [its TV palette](../clients/web/src/tv/tokens.css). Tailwind imports [tokens.css](../clients/web/src/tokens.css) and Compose consumes [DesignTokens.kt](../clients/android/app/src/main/java/app/ferelix/DesignTokens.kt). The generator converts a 16px root into rem for Web text and spacing. Android uses sp for type, dp for spacing and radius. Durations use milliseconds. The shared radius excludes circles and pills. Preserve platform-specific contrast, legibility, reduced motion and system scaling. Check the optimized Android grid caption as well as the standard shelf.

## Adding a client

Add a platform ID and label to [parity.json](../specs/parity.json). Assign a status per feature, initially planned or outside with rationale. Extend the evidence resolver in [parity.mjs](../dev/parity.mjs) for the new source and test roots. Add a token output using native units. Consume the same JSON scenarios and fixture API in native tests. Add a capture runner and references for that profile, wire it into CI, and update the skills and report labels. Keep future platforms out of the verified set until a runner exists.

# Cross-platform verification

Use the repository root, pinned tools, `nvm use` in each shell and the Android environment in [AGENTS.md](../AGENTS.md). Install project dependencies with `pnpm bootstrap`. Use JDK 21, Linux x86_64 with KVM and an Android SDK with platform 36, platform tools, emulator and command-line tools for instrumented tests.

The active player has four visual checks per profile. `controls` covers the transport bar, and `controls-audio`, `controls-subtitles` and `controls-quality` open the real menus. Android captures each popup in its own window. All layouts use the same playback plan and track fixtures. Tests also check the selected flags, the original resolution option, a smaller size and the absence of a Stop button independently of the pixel threshold. The next episode screen has a separate `player` reference.

## Fast checks

| Command | What it checks |
| --- | --- |
| `pnpm design:generate` | Regenerates both themes and the Markdown feature matrix from JSON |
| `pnpm design:check` | Rejects stale output, missing source/test/spec links, unlisted Web views or literal Vue and Compose routes, missing profile references and incomplete status assignments |
| `pnpm test:dev` | Tooling tests including the matrix validator and selected OpenAPI field types |
| `pnpm test:contracts` | Pytest, Vitest and JUnit examples for viewing, shelf order and resolved tracks |
| `pnpm test` | Design checks, development tests, server and Web suites |
| `cd clients/android && ./gradlew :app:testDebugUnitTest :app:lintDebug` | Android unit tests and lint including translation parity |

The [shared examples](../contracts/scenarios) link server decisions to client assertions. Viewing inputs include persisted state and optional segment bounds. Server tests produce the expected eligibility and percentage. Client tests consume those projected fields, render or adapt them and check the outcome. Tracks use the same language preferences and source file. The server resolves absolute indexes and both clients test their selection from the response. Continue watching is a client merge tested in Vitest and JUnit. The preferences cases test partial edits, clearing languages and retaining hidden values in all three suites. Extend the scenario and each relevant consumer together. For API changes run `pnpm sync:api` and inspect generated diffs.

## Visual checks

Install Chromium and the two emulator images once. The Web references use Liberation Sans on Linux (`fonts-liberation` on Ubuntu or `liberation-sans-fonts` on Fedora). The capture checks for this font before taking screenshots and loads the report flag from a test-only Adwaita Mono dependency. Android uses API 36 (default revision 2 and Android TV revision 4). The fixture uses plain 1080×2400 and 1920×1080 displays to keep system insets independent of installed device skins.

```bash
nvm use
pnpm --dir clients/tizen install --frozen-lockfile
pnpm --dir clients/web exec playwright install chromium --only-shell
"$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" 'system-images;android-36;default;x86_64' 'system-images;android-36;android-tv;x86_64'
pnpm visual
```

- `pnpm visual:web` starts a loopback Vite test server and isolates browser accounts. Chromium runs at 1440×900 and 390×844 with a touch profile on mobile.
- `pnpm visual:tizen` captures the browser TV mode and the compiled Samsung widget at 1920×1080 with the same offline catalogue. Both profiles play a one-second silent VP8 fixture in Chromium. The controls snapshot uses the same opaque video background on both profiles after verifying startup and pause. The interactive test checks HTML buffered time, timeline focus and menu restoration. The TV login reference uses the compiled widget. The test checks rejected setup, automatic QR generation and Samsung Done on both fields. The Web login captures the full page for narrow layouts. Compare its captures in `.visual/tizen/` to `.visual/webtv/` using the regular visual threshold. The report compares Web TV with its own references. Additional checks cover long OK, bulk preview and confirmation, external identity collisions, advanced filters, profile devices, reports, FR home and movie detail, and the Samsung setup gate before pairing. Review layout and focus against Android TV separately. Device decoding and signing require Samsung testing.
- `pnpm visual:android` builds debug and test APKs and starts temporary headless, silent Pixel 6 and 1080p TV emulators. The runner checks the generated AVD name, targets only its serial and uses an ADB reverse tunnel to the same loopback fixture API. Ports 5582 and 5584 must be free. After building, `bash dev/capture-android.sh tv` or `phone` repeats one profile. The tests cover the navigation host, search, the next-episode screen and selected touch or remote interactions.
- [Fixture data](../contracts/fixtures) and [the offline API](../clients/web/tests/visual/catalogue.mjs) provide deterministic titles, order, tracks and geometric images. No account, external artwork or media library is needed. The settings example shows playback preferences for an associated device. On Android the runner also saves an autoplay change and opens a new arrival. Desktop, mobile and Android freeze the next-episode component at seven seconds. Web TV and the Samsung wrapper reach it through a fixture playback session.
- `pnpm visual:report` compares the latest local files in `.visual/` with [references](references) and writes a standalone `.visual/index.html`. Run the full capture for current evidence. A partial rerun leaves other profiles untouched. The comparison fails for missing images, dimension changes or more than 0.1% differing pixels after pixelmatch's 0.1 color threshold and anti-alias filtering. A small change can fall below that threshold. Use semantic tests for critical states.
- Open the gallery. Compare each screen horizontally within the profile, then check identity, content and actions across profiles. Verify translations and uncovered states separately. After reviewing an intended change, copy just the affected image, for example `cp .visual/phone/movie.png design/references/phone/movie.png`. Rerun and inspect the diff. Never refresh all images merely to clear CI.

## Pull requests

Client, server application and shared specification changes run Web tests, design checks, Android unit tests and lint. Server tests and the API projection check also run for server or shared changes. See [check_scope.py](../.github/scripts/check_scope.py). The review job reports suite outcomes and direct matches from the matrix.

Automatic PR checks skip the browser captures and Android emulators. For UI changes, capture the affected profiles locally or run **Actions → Interface checks → Run workflow** on the branch. Attach the evidence to the PR. A green PR alone does not establish visual parity.

Report each affected profile, its changed behavior or reason for no change, actual test results, visual evidence, known deviations and any skipped checks. A successful image comparison alone does not establish feature completeness. Use the cross-platform skill for a separate review of intent and behavior.

## Nightly and manual interface checks

[Interface checks](../.github/workflows/visuals.yml) run at 02:17 UTC on the head of `main` unless that commit already passed on `main`. A failed or cancelled run is retried the next night if the commit is still current. Manual runs always capture the selected ref. Releases and pre-releases can proceed independently, even if a visual regression is still under investigation.

The job runs `pnpm visual:report --web-only` for desktop, mobile and Web TV/Samsung before Android setup. If this fails, the job uploads the partial report and stops. Otherwise it runs the phone and TV interaction tests and compares the five Web and Android profiles. The Windows and Linux jobs use the same capture decision and exercise the real Tauri shell with libmpv loaded. They check keyboard and pointer input on the local passthrough setting. The report job combines all seven profiles. The **ferelix-interfaces** artifact contains the report and available captures even when comparison fails.


## Native desktop

The native gallery includes a cold start with setup pending, sign-in with a fixed QR destination, active controls and the three track and quality menus. The harness holds the first setup response until the logo finishes animating and checks that navigation never replays it.

Run the [desktop fixture harness](../clients/desktop/README.md#verify) on each OS. Inspect the reference gallery in design/references/windows or design/references/linux. Use the same architecture and rendering settings when comparing screenshots. GPU video planes, HDR and receiver output require independent playback checks.

Manual **Test Suite** runs additionally build each desktop target. They use ephemeral keys for the Windows installer reconstruction and Linux repository tests. No package is published. Pull requests keep the fast tests and UI build.

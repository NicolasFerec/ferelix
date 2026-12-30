---
name: ferelix-cross-platform
description: Implement or review a Ferelix product change across server, Web and Android including API projections, playback, feature parity and adding new clients. Excludes purely operational packaging work.
---

Use [coverage](../../../specs/coverage.md) to locate the feature, current differences, specification, source and tests. Verify the current call sites. One implementation can serve several profiles. Include both physical files and editorial items, Web narrow layouts, touch and TV where relevant.

Apply the [agreed client decisions](../../../specs/audit.md) to new clients as well. Check shelf order and empty Home, arrival receipts, account playback defaults, the two end-of-episode actions and the Web administration boundary. Preserve native navigation.

1. State the common outcome, owning layer, affected clients and native differences. Check the [audit](../../../specs/audit.md) before treating an existing gap as intentional. Keep a client-specific request scoped.
2. Put shared decisions in server projections where feasible. Preserve established sessions and legacy compatibility. Follow the root API sync workflow for response changes. Check Kotlin JSON readers as well as generated Web types.
3. For a common rule, add the same input and expected outcome under [scenarios](../../../contracts/scenarios) and exercise production paths in the relevant suites. Use [the test instructions](../../../design/verification.md). For new features or scope changes update [parity.json](../../../specs/parity.json), specifications and generated coverage.
4. Review the diff a second time from the perspective of the other client. Trace a failure, a retry, an empty state and navigation back. Report per-profile changes, unchanged rationale, actual tests and gaps. Point to concrete regressions by file and line. Do not equate matrix status with test success.

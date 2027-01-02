import unittest

from check_scope import checks, product_checks


class CheckScopeTests(unittest.TestCase):
    def test_mobile_and_docs(self):
        self.assertEqual(checks(["clients/android/app/Main.kt", "docs/releases.md"]), (False, False))

    def test_independent_suites(self):
        self.assertEqual(checks(["clients/web/src/app.ts", "README.md"]), (True, False))
        self.assertEqual(checks(["server/tests/test_api.py"]), (False, True))

    def test_cross_directory_moves_check_both_sides(self):
        self.assertEqual(checks(["clients/web/a", "server/tests/a"]), (True, True))

    def test_shared_or_unknown_files_keep_full_coverage(self):
        for path in ["server/app/main.py", ".github/workflows/ci.yml", "new/file"]:
            self.assertEqual(checks(["docs/help.md", path]), (True, True))

    def test_product_checks_follow_all_clients_and_their_api(self):
        for path in [
            "clients/android/a.kt",
            "clients/web/a.vue",
            "clients/desktop/src-tauri/src/player.rs",
            ".github/actions/build-desktop/action.yml",
            "clients/future/a.swift",
            "server/app/services/viewing.py",
            "contracts/scenarios/test.json",
            "design/foundations/tokens.json",
            "specs/parity.json",
            ".github/workflows/visuals.yml",
        ]:
            self.assertTrue(product_checks([path]), path)
        self.assertFalse(product_checks(["server/tests/a.py", "docs/releases.md", "linux/build.sh"]))

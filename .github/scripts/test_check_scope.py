import unittest

from check_scope import checks


class CheckScopeTests(unittest.TestCase):
    def test_mobile_and_docs(self):
        self.assertEqual(checks(["clients/android-tv/app/Main.kt", "docs/launch.md"]), (False, False))

    def test_independent_suites(self):
        self.assertEqual(checks(["clients/web/src/app.ts", "README.md"]), (True, False))
        self.assertEqual(checks(["server/tests/test_api.py"]), (False, True))

    def test_cross_directory_moves_check_both_sides(self):
        self.assertEqual(checks(["clients/web/a", "server/tests/a"]), (True, True))

    def test_shared_or_unknown_files_keep_full_coverage(self):
        for path in ["server/app/main.py", ".github/workflows/ci.yml", "new/file"]:
            self.assertEqual(checks(["docs/help.md", path]), (True, True))

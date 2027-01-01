import hashlib
import unittest
from unittest.mock import call, patch

from google_play import EDITS, distribute, prepare_internal

PATH = EDITS + "/edit"
VERSION = "0.1.0-alpha.12"
DATA = b"signed bundle"
BUNDLE = {"versionCode": 100014, "sha256": hashlib.sha256(DATA).hexdigest()}
TRACKS = {"tracks": [{"track": "internal"}, {"track": "alpha"}]}


class PlayTests(unittest.TestCase):
    def setUp(self):
        mock = patch("google_play.request")
        self.request = mock.start()
        self.addCleanup(mock.stop)

    def test_internal_merge_commits_directly(self):
        version = "dev-" + "a" * 40
        bundle = dict(BUNDLE, versionCode=220000)
        self.request.side_effect = [{"id": "edit"}, TRACKS, {}, bundle, {}, {}, {}]
        distribute(version, "internal", "true", DATA, 220000)
        self.assertEqual(self.request.call_args_list[4].args[1], PATH + "/tracks/internal")
        self.request.assert_called_with("POST", PATH + ":commit")

    def test_internal_only(self):
        for version, track in [("dev-" + "a" * 40, "alpha"), ("dev-main", "internal")]:
            with self.assertRaises(ValueError):
                distribute(version, track, "true", DATA, 220000)
        self.request.assert_not_called()

    @patch("google_play.git", return_value="b" * 40)
    def test_reject_unmerged_source(self, _):
        with self.assertRaisesRegex(ValueError, "on main"):
            prepare_internal("a" * 40)

    def test_validate_only(self):
        self.request.side_effect = [{"id": "edit"}, TRACKS, {}, BUNDLE, {}, {}, {}]
        distribute(VERSION, "internal", "false", DATA, 100014)
        self.assertEqual(
            self.request.call_args_list,
            [
                call("POST", EDITS, {}),
                call("GET", PATH + "/tracks"),
                call("GET", PATH + "/bundles"),
                call("POST", "/upload" + PATH + "/bundles?uploadType=media", DATA),
                call(
                    "PUT",
                    PATH + "/tracks/internal",
                    {
                        "track": "internal",
                        "releases": [
                            {
                                "name": VERSION,
                                "versionCodes": ["100014"],
                                "status": "completed",
                            }
                        ],
                    },
                ),
                call("POST", PATH + ":validate"),
                call("DELETE", PATH),
            ],
        )

    def test_promote_same_bundle_without_reupload(self):
        self.request.side_effect = [
            {"id": "edit"},
            TRACKS,
            {"bundles": [BUNDLE]},
            {},
            {},
            {},
        ]
        distribute(VERSION, "alpha", "true", DATA, 100014)
        self.assertEqual(
            self.request.call_args_list[3].args[:2], ("PUT", PATH + "/tracks/alpha")
        )
        self.assertEqual(
            self.request.call_args_list[-2:],
            [call("POST", PATH + ":validate"), call("POST", PATH + ":commit")],
        )

    def test_reject_unsafe_inputs_before_contacting_play(self):
        for args in [
            (VERSION, "production", "true"),
            ("../bad", "internal", "true"),
            (VERSION, "internal", "yes"),
        ]:
            with self.assertRaises(ValueError):
                distribute(*args, DATA, 100014)
        self.request.assert_not_called()

    def test_reject_conflicting_track(self):
        for release in [
            {"status": "draft"},
            {"status": "completed", "versionCodes": ["100015"]},
        ]:
            tracks = {"tracks": [{"track": "internal", "releases": [release]}]}
            self.request.side_effect = [{"id": "edit"}, tracks, {}]
            with self.assertRaises(ValueError):
                distribute(VERSION, "internal", "true", DATA, 100014)
            self.request.assert_called_with("DELETE", PATH)

    def test_wrong_version_or_digest_aborts(self):
        for bad in [dict(BUNDLE, versionCode=1), dict(BUNDLE, sha256="wrong")]:
            self.request.side_effect = [{"id": "edit"}, TRACKS, {}, bad, {}]
            with self.assertRaises(ValueError):
                distribute(VERSION, "alpha", "true", DATA, 100014)
            self.request.assert_called_with("DELETE", PATH)

    def test_validation_failure_never_commits(self):
        self.request.side_effect = [
            {"id": "edit"},
            TRACKS,
            {},
            BUNDLE,
            {},
            RuntimeError("invalid"),
            {},
        ]
        with self.assertRaisesRegex(RuntimeError, "invalid"):
            distribute(VERSION, "internal", "true", DATA, 100014)
        self.request.assert_called_with("DELETE", PATH)
        self.assertNotIn(call("POST", PATH + ":commit"), self.request.call_args_list)

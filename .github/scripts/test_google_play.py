import hashlib
import unittest
from unittest.mock import call, patch

from google_play import EDITS, distribute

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

    def test_validate_only(self):
        self.request.side_effect = [{"id": "edit"}, TRACKS, {}, BUNDLE, {}, {}, {}]
        distribute(VERSION, "false", DATA)
        self.assertEqual(
            self.request.call_args_list,
            [
                call("POST", EDITS, {}),
                call("GET", PATH + "/tracks"),
                call("GET", PATH + "/bundles"),
                call("POST", "/upload" + PATH + "/bundles?uploadType=media", DATA),
                call(
                    "PUT",
                    PATH + "/tracks/alpha",
                    {
                        "track": "alpha",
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
        distribute(VERSION, "true", DATA)
        self.assertEqual(
            self.request.call_args_list[3].args[:2], ("PUT", PATH + "/tracks/alpha")
        )
        self.assertEqual(
            self.request.call_args_list[-2:],
            [call("POST", PATH + ":validate"), call("POST", PATH + ":commit")],
        )

    def test_reject_unsafe_inputs_before_contacting_play(self):
        for args in [
            ("0.1.0-dev.1", "true"),
            ("../bad", "true"),
            (VERSION, "yes"),
        ]:
            with self.assertRaises(ValueError):
                distribute(*args, DATA)
        self.request.assert_not_called()

    def test_no_fallback_to_internal_or_production(self):
        tracks = {"tracks": [{"track": name} for name in ("internal", "qa", "production")]}
        self.request.side_effect = [{"id": "edit"}, tracks, {}]
        with self.assertRaisesRegex(ValueError, "closed test"):
            distribute(VERSION, "true", DATA)
        self.assertEqual(self.request.call_args_list, [
            call("POST", EDITS, {}), call("GET", PATH + "/tracks"), call("DELETE", PATH)
        ])

    def test_new_preview_is_committed_to_closed_testing(self):
        self.request.side_effect = [{"id": "edit"}, TRACKS, {}, BUNDLE, {}, {}, {}]
        distribute(VERSION, "true", DATA)
        update = self.request.call_args_list[4]
        self.assertEqual(update.args[:2], ("PUT", PATH + "/tracks/alpha"))
        self.assertEqual(update.args[2]["track"], "alpha")
        self.request.assert_called_with("POST", PATH + ":commit")

    def test_stable_is_committed_to_closed_testing(self):
        bundle = dict(BUNDLE, versionCode=100093)
        self.request.side_effect = [{"id": "edit"}, TRACKS, {}, bundle, {}, {}, {}]
        distribute("0.1.0", "true", DATA)
        update = self.request.call_args_list[4]
        self.assertEqual(update.args[:2], ("PUT", PATH + "/tracks/alpha"))
        self.assertEqual(update.args[2]["releases"][0]["versionCodes"], ["100093"])
        self.request.assert_called_with("POST", PATH + ":commit")

    def test_reject_conflicting_track(self):
        for release in [
            {"status": "draft"},
            {"status": "completed", "versionCodes": ["100015"]},
        ]:
            tracks = {"tracks": [{"track": "alpha", "releases": [release]}]}
            self.request.side_effect = [{"id": "edit"}, tracks, {}]
            with self.assertRaises(ValueError):
                distribute(VERSION, "true", DATA)
            self.request.assert_called_with("DELETE", PATH)

    def test_wrong_version_or_digest_aborts(self):
        for bad in [dict(BUNDLE, versionCode=1), dict(BUNDLE, sha256="wrong")]:
            self.request.side_effect = [{"id": "edit"}, TRACKS, {}, bad, {}]
            with self.assertRaises(ValueError):
                distribute(VERSION, "true", DATA)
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
            distribute(VERSION, "true", DATA)
        self.request.assert_called_with("DELETE", PATH)
        self.assertNotIn(call("POST", PATH + ":commit"), self.request.call_args_list)

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent


class VisualScheduleTests(unittest.TestCase):
    def plan(self, event, successful_runs):
        workflow = (Path(__file__).parent.parent / "workflows/visuals.yml").read_text()
        script = dedent(workflow.split("id: select", 1)[1].split("run: |\n", 1)[1].split("\n\n", 1)[0])
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            subprocess.run(
                ["bash", "-eu", "-c", """
                gh() {
                    [[ "$GITHUB_EVENT_NAME" == schedule ]]
                    [[ "$2" == *"/visuals.yml/runs?branch=main&head_sha=abc&status=success&"* ]]
                    echo "$RUNS"
                }
                """ + script],
                env={
                    "PATH": os.environ["PATH"],
                    "GITHUB_EVENT_NAME": event,
                    "GITHUB_REPOSITORY": "owner/repo",
                    "GITHUB_SHA": "abc",
                    "GITHUB_STEP_SUMMARY": os.devnull,
                    "GITHUB_OUTPUT": str(output),
                    "RUNS": str(successful_runs),
                },
                check=True,
            )
            return output.read_text().strip()

    def test_schedule_skips_only_successful_commits(self):
        self.assertEqual(self.plan("schedule", 0), "capture=true")
        self.assertEqual(self.plan("schedule", 1), "capture=false")

    def test_manual_run_always_captures(self):
        self.assertEqual(self.plan("workflow_dispatch", 1), "capture=true")

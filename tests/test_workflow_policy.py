"""Workflow policy (plan 7.4 / 7.6, H-03 / L-19), adapted from hub tests/test_workflow_timeouts.py.

Every job: timeout-minutes <= 90 and the kill switch ``vars.AUTOPILOT_PAUSED != 'true'``. Every workflow: its own
concurrency group ``${{ github.workflow }}`` with cancel-in-progress false. No keepalive commit (plan 7.6:
'keepalive 커밋 0'; hub keepalive and the dead-man watch cover the 60-day pause). A workflow that still commits
must use scripts/safe_push.sh with fetch-depth 0. No Kakao, no ``${{ github.event.* }}`` / ``${{ inputs.* }}``
inside ``run:``.

The CI runner has no PyYAML, so the workflow is read with a small indentation parser; PyYAML, when present,
cross-checks the same facts.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WF_DIR = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def all_workflows() -> list[Path]:
    return sorted(p for p in WF_DIR.glob("*.y*ml"))


def _block(lines: list[str], start: int, indent: int) -> list[str]:
    out = []
    for line in lines[start + 1:]:
        if line.strip() and not line.lstrip().startswith("#") and len(line) - len(line.lstrip()) <= indent:
            break
        out.append(line)
    return out


def _scalar(block: list[str], key: str, indent: int) -> str | None:
    for line in block:
        m = re.match(rf"^ {{{indent}}}{re.escape(key)}:\s*(.*?)\s*$", line)
        if m:
            return m.group(1)
    return None


def parse(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    wf: dict = {"concurrency": None, "jobs": {}}
    for i, line in enumerate(lines):
        if line == "concurrency:":
            blk = _block(lines, i, 0)
            wf["concurrency"] = {"group": _scalar(blk, "group", 2), "cancel-in-progress": _scalar(blk, "cancel-in-progress", 2)}
        elif line.startswith("concurrency:"):
            wf["concurrency"] = {"group": line.split(":", 1)[1].strip(), "cancel-in-progress": None}
        if line == "jobs:":
            jobs_blk = _block(lines, i, 0)
            for j, jl in enumerate(jobs_blk):
                m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", jl)
                if m:
                    jb = _block(jobs_blk, j, 2)
                    wf["jobs"][m.group(1)] = {"if": _scalar(jb, "if", 4), "timeout-minutes": _scalar(jb, "timeout-minutes", 4)}
    return wf


class TestWorkflowPolicy(unittest.TestCase):
    def test_there_is_a_workflow(self) -> None:
        self.assertTrue(all_workflows())
        for p in all_workflows():
            self.assertTrue(parse(p)["jobs"], p.name)

    def test_timeouts(self) -> None:
        for p in all_workflows():
            for job_id, job in parse(p)["jobs"].items():
                t = job["timeout-minutes"]
                self.assertIsNotNone(t, f"{p.name}:{job_id}")
                self.assertLessEqual(int(t), 90, f"{p.name}:{job_id}")

    def test_own_concurrency_group(self) -> None:
        for p in all_workflows():
            c = parse(p)["concurrency"]
            self.assertIsNotNone(c, p.name)
            self.assertEqual(c["group"], "${{ github.workflow }}", p.name)
            self.assertEqual(c["cancel-in-progress"], "false", p.name)

    def test_paused_switch_on_every_job(self) -> None:
        for p in all_workflows():
            for job_id, job in parse(p)["jobs"].items():
                cond = job["if"] or ""
                self.assertIn("vars.AUTOPILOT_PAUSED != 'true'", cond, f"{p.name}:{job_id}")
                # combined with the job's own condition by &&, never by ||
                self.assertNotIn("||", cond, f"{p.name}:{job_id}")

    def test_deploy_keeps_its_own_condition(self) -> None:
        jobs = parse(WF_DIR / "daily-pseo-deploy.yml")["jobs"]
        self.assertEqual(
            jobs["deploy-pages"]["if"],
            "vars.AUTOPILOT_PAUSED != 'true' && needs.build-and-audit.outputs.deploy == 'true'",
        )

    def test_no_keepalive_commit(self) -> None:
        for p in all_workflows():
            text = p.read_text(encoding="utf-8")
            self.assertNotRegex(text.lower(), r"keep-?alive", p.name)
            self.assertNotIn("sync_status.json", text, p.name)

    def test_committing_workflows_use_safe_push(self) -> None:
        for p in all_workflows():
            text = p.read_text(encoding="utf-8")
            if "git commit" not in text and "git push" not in text:
                continue
            self.assertIn("scripts/safe_push.sh", text, p.name)
            self.assertNotRegex(text, r"git push|git pull", p.name)
            self.assertIn("fetch-depth: 0", text, p.name)

    def test_failure_policy_grep(self) -> None:
        rx = re.compile(r"(push|pull|commit|git add|cp|mv|rsync).*\|\| true")
        for p in all_workflows():
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(rx.search(line), f"{p.name}:{i}")

    def test_no_kakao_and_no_direct_interpolation(self) -> None:
        for p in all_workflows():
            text = p.read_text(encoding="utf-8")
            self.assertEqual(text.count("KAKAO_"), 0, p.name)
            in_run = False
            for i, line in enumerate(text.splitlines(), 1):
                stripped = line.strip()
                if re.match(r"^-?\s*run:", stripped):
                    in_run = True
                    run_indent = len(line) - len(line.lstrip())
                    self.assertNotRegex(stripped, r"\$\{\{ *(github\.event|inputs)", f"{p.name}:{i}")
                    continue
                if in_run:
                    if stripped and len(line) - len(line.lstrip()) <= run_indent:
                        in_run = False
                    else:
                        self.assertNotRegex(line, r"\$\{\{ *(github\.event|inputs)", f"{p.name}:{i}")

    def test_matches_pyyaml_when_available(self) -> None:
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed (the indentation parser above is the gate)")
        for p in all_workflows():
            data = yaml.safe_load(p.read_text(encoding="utf-8"))
            mine = parse(p)
            self.assertEqual(data["concurrency"]["group"], mine["concurrency"]["group"], p.name)
            self.assertIs(data["concurrency"]["cancel-in-progress"], False, p.name)
            self.assertEqual(set(data["jobs"]), set(mine["jobs"]), p.name)
            for job_id, job in data["jobs"].items():
                self.assertEqual(str(job.get("if")), mine["jobs"][job_id]["if"], f"{p.name}:{job_id}")
                self.assertEqual(str(job.get("timeout-minutes")), mine["jobs"][job_id]["timeout-minutes"], f"{p.name}:{job_id}")


if __name__ == "__main__":
    unittest.main()

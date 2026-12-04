#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent) per DraftByte's AI policy; self-reported, pending human review.
"""Build docs terminal demos from REAL recorded sessions of the DraftByte CLI tools.

For every CLI tool this script actually runs the tool against a small,
representative sample (real repositories for dbcheck / deadlink, generated
fixtures for envsync / slopguard / plainaudit, the live machine for pocketbox),
captures stdout+stderr, and converts the session into a JSON typing script:

    {tool, version, recorded_at, command, cwd, exit_code,
     script: [{delay_ms, text, cls}, ...]}

Honesty rules baked in:
- The session is genuinely recorded (subprocess run, exit code kept).
- Text is plain (ANSI colors stripped); the frontend re-colors spans by `cls`.
- Nothing here executes in the browser: it is a typed replay, labelled
  "RECORDED SESSION" in the UI.

Usage:
  python3 scripts/build_demos.py --repos-dir /workspace/draftbyte/health \
      --out data/demos.json

Stdlib only; offline (all tool invocations use --offline / local samples).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# Base typing speed: ~14 ms per character of a line, clamped so long output
# lines don't stall the replay and short ones still feel typed.
MIN_DELAY = 8
MAX_DELAY = 90
PROMPT_DELAY = 450       # pause after a command line before output starts
SECTION_DELAY = 260      # pause between commands / blank lines


def clean(text):
    return ANSI_RE.sub("", text)


def classify(tool, line):
    """Map a plain output line to a color class (null = default ink)."""
    s = line.strip()
    if tool == "dbcheck":
        if s.startswith("OK:") or "valid" in s.lower():
            return "ok"
        if s.startswith("WARNING") or "differs" in s:
            return "warn"
        if s.startswith("FAIL") or "error" in s.lower():
            return "err"
    if tool == "envsync":
        if s.startswith("envsync:"):
            return "err" if "drift" in s else None
        if s.startswith(("MISSING", "EXTRA", "EMPTY", "MISMATCH")):
            return "warn"
        if s.endswith("finding(s)"):
            return "muted"
    if tool == "deadlink":
        if s.startswith(("Files scanned", "Links checked", "Links skipped")):
            return "muted"
        if s.startswith("Broken links"):
            return "ok" if s.rstrip().endswith(": 0") else "err"
        if s.startswith("BROKEN"):
            return "err"
    if tool == "slopguard":
        if "STDLIB" in s and "—" in s:
            return "ok"
        if "SUSPECT" in s or "UNVERIFIED" in s:
            return "warn"
        if s.startswith(("files_scanned", "verdict")):
            return "muted"
    if tool == "pocketbox":
        if s.startswith("==") or s.startswith("snapshot at"):
            return "muted"
    if tool == "plainaudit":
        if s.startswith("plainaudit:"):
            return "ok"
    if tool == "agentsweep":
        if s.startswith("agentsweep ") and "finding(s)" in s:
            return "err"
        if s.startswith("[CRITICAL]"):
            return "err"
        if s.startswith("[WARN]"):
            return "warn"
        if s.startswith("[INFO]"):
            return "muted"
        if s.startswith("fix:"):
            return "muted"
        if s.startswith("Honest note:"):
            return "muted"
    if s.lower().startswith(("error", "traceback", "fatal")):
        return "err"
    return None


def delay_for(line):
    if not line.strip():
        return SECTION_DELAY // 2
    return max(MIN_DELAY, min(MAX_DELAY, int(len(line) * 13)))


def run(cmd, cwd=None, env=None, check=True):
    p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=120)
    if check and p.returncode not in (0, 1, 5):  # 1 = envsync drift gate, expected
        raise RuntimeError("command %r exited %d: %s"
                           % (cmd, p.returncode, p.stdout.decode()[:400]))
    return p.returncode, clean(p.stdout.decode("utf-8", "replace"))


def to_script(tool, command_line, output_text, exit_code=0):
    """Convert a captured session to [{delay_ms, text, cls}, ...]."""
    steps = [{"delay_ms": PROMPT_DELAY, "text": "$ " + command_line, "cls": "cmd"}]
    for line in output_text.rstrip("\n").splitlines():
        steps.append({"delay_ms": delay_for(line), "text": line,
                      "cls": classify(tool, line)})
    if exit_code not in (0,):
        steps.append({"delay_ms": SECTION_DELAY,
                      "text": "[exit code %d — CI gate, expected]" % exit_code,
                      "cls": "muted"})
    return steps


def session(db, tool, command_line, code, text, cwd="~/workshop"):
    return {
        "tool": tool,
        "version": db["versions"][tool],
        "recorded_at": db["recorded_at"],
        "command": command_line,
        "cwd": cwd,
        "exit_code": code,
        "script": to_script(tool, command_line, text, code),
    }


def make_envsync_fixture(tmp):
    d = tmp / "envsync-demo"
    d.mkdir()
    (d / ".env.example").write_text(
        "# example template\nAPP_NAME=demo\nSMTP_HOST=smtp.example\nRETRIES=3\n",
        encoding="utf-8")
    (d / ".env").write_text(
        "# live config, drifted on purpose for the demo\nAPP_NAME=demo\nSMTP_HOST=\n"
        "RETRIES=3\nCACHE_TTL=600\n",
        encoding="utf-8")
    return d


def make_slopguard_fixture(tmp):
    d = tmp / "slopguard-demo"
    d.mkdir()
    (d / "report.py").write_text(
        "import argparse\nimport csvtools\nimport jsonschemafy\nimport os\n",
        encoding="utf-8")
    return d


def make_agentsweep_fixture(tmp):
    d = tmp / "agentsweep-demo"
    d.mkdir()
    (d / ".claude").mkdir()
    (d / "app.py").write_text("import json\nprint(json.dumps({'ok': True}))\n",
                              encoding="utf-8")
    (d / ".env").write_text("# masked placeholder values, committed on purpose "
                            "for the demo\nAPI_KEY=***\n",
                            encoding="utf-8")
    (d / ".aider.chat.history.md").write_text(
        "# Aider chat session\n> added app.py\n", encoding="utf-8")
    (d / ".claude" / "settings.local.json").write_text(
        '{"permissions": {"allow": ["Bash(ls)"]}}\n', encoding="utf-8")
    (d / "AGENTS.md").write_text("# Agent instructions\nBe honest.\n",
                                 encoding="utf-8")
    return d


def capture_all(repos, recorded_at):
    """Run every CLI tool for real; return {tool: session}."""
    tmp = Path(tempfile.mkdtemp(prefix="draftbyte-demos-"))
    db = {"recorded_at": recorded_at, "versions": {}}
    sessions = {}
    try:
        # --- dbcheck: validate the profile repo's real provenance record -----
        dbcheck = repos / "draftbyte"
        code, text = run([sys.executable, "dbcheck/dbcheck.py", "validate",
                          "provenance.json"], cwd=dbcheck)
        db["versions"]["dbcheck"] = "0.1.0 (format)"
        sessions["dbcheck"] = session(db, "dbcheck",
                                      "python3 dbcheck/dbcheck.py validate provenance.json",
                                      code, text, cwd="draftbyte/")

        # --- pocketbox: live snapshot of this machine ------------------------
        code, text = run([sys.executable, "pocketbox.py", "--compact"], cwd=repos / "pocketbox")
        db["versions"]["pocketbox"] = "0.1.0"
        sessions["pocketbox"] = session(db, "pocketbox", "python3 pocketbox.py --compact",
                                        code, text, cwd="pocketbox/")

        # --- plainaudit: real small tree (the slopguard fixture sources) -----
        target = repos / "deadlink" / "src"
        audit_out = tmp / "AUDIT_PACKET.md"
        code, text = run([sys.executable, "plainaudit.py", str(target),
                          "-o", str(audit_out)], cwd=repos / "plainaudit")
        text = text.replace(str(audit_out), "AUDIT_PACKET.md")
        db["versions"]["plainaudit"] = "0.1.0"
        sessions["plainaudit"] = session(db, "plainaudit",
                                         "python3 plainaudit.py deadlink/src",
                                         code, text, cwd="plainaudit/")

        # --- envsync: generated drift fixture (exit 1 is the CI gate) --------
        envdir = make_envsync_fixture(tmp)
        envsync_py = repos / "envsync" / "envsync.py"
        code, text = run([sys.executable, str(envsync_py), ".env.example", ".env"],
                         cwd=envdir, check=False)
        db["versions"]["envsync"] = "0.1.0"
        sessions["envsync"] = session(db, "envsync",
                                      "python3 envsync.py .env.example .env",
                                      code, text, cwd="myproject/")

        # --- deadlink: offline check of a real docs tree ----------------------
        deadlink_py = repos / "deadlink" / "src" / "deadlink.py"
        code, text = run([sys.executable, str(deadlink_py), "--offline",
                          str(repos / "fix-catalog" / "docs")],
                         cwd=repos / "deadlink", check=False)
        db["versions"]["deadlink"] = "0.1.0"
        sessions["deadlink"] = session(db, "deadlink",
                                       "python3 deadlink.py --offline ../fix-catalog/docs",
                                       code, text, cwd="deadlink/")

        # --- slopguard: generated fixture with two suspect imports -----------
        sgdir = make_slopguard_fixture(tmp)
        sg = repos / "slopguard"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(sg / "src")
        code, text = run([sys.executable, "-m", "slopguard", "--offline", str(sgdir)],
                         cwd=sg, env=env, check=False)
        text = text.replace(str(sgdir) + "/", "")
        db["versions"]["slopguard"] = "0.1.0"
        sessions["slopguard"] = session(db, "slopguard",
                                        "python3 -m slopguard --offline myproject/",
                                        code, text, cwd="slopguard/")

        # --- agentsweep: real scan of a fixture repo seeded with AI artifacts
        # (.aider history, .claude local settings, committed .env). Exit 1 is
        # the CI gate, expected here.
        aswdir = make_agentsweep_fixture(tmp)
        subprocess.run(["git", "init", "-q", "."], cwd=aswdir, check=True)
        subprocess.run(["git", "add", "-A"], cwd=aswdir, check=True)
        subprocess.run(["git", "-c", "user.email=demo@draftbyte", "-c",
                        "user.name=demo", "commit", "-qm", "seed"],
                       cwd=aswdir, check=True)
        asw_py = repos / "agentsweep" / "src" / "agentsweep.py"
        code, text = run([sys.executable, str(asw_py), ".",
                          "--git-history", "5"], cwd=aswdir, check=False)
        text = text.replace(str(aswdir) + "/", "")
        db["versions"]["agentsweep"] = "0.1.0"
        sessions["agentsweep"] = session(db, "agentsweep",
                                         "python3 agentsweep.py . --git-history 5",
                                         code, text, cwd="myproject/")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return db, sessions


def main(argv=None):
    ap = argparse.ArgumentParser(description="Record real CLI sessions into demos.json")
    ap.add_argument("--repos-dir", required=True,
                    help="directory containing the draftbyte tool clones")
    ap.add_argument("--out", default="data/demos.json")
    args = ap.parse_args(argv)

    repos = Path(args.repos_dir).resolve()
    missing = [n for n in ("draftbyte", "pocketbox", "plainaudit", "envsync",
                           "deadlink", "slopguard", "agentsweep") if not (repos / n).exists()]
    if missing:
        raise SystemExit("error: missing tool clones in %s: %s" % (repos, ", ".join(missing)))

    recorded_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _, sessions = capture_all(repos, recorded_at)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "_honesty": ("Each session below was really recorded by running the tool "
                     "on a small sample (see scripts/build_demos.py). The page replays "
                     "the typed transcript; nothing executes in your browser."),
        "recorded_at": recorded_at,
        "sessions": sessions,
    }
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for tool, s in sorted(sessions.items()):
        print("%-11s exit=%d  %d steps  v%s" % (tool, s["exit_code"],
                                                len(s["script"]), s["version"]))
    print("wrote %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

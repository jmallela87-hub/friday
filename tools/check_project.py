"""Static consistency checks for the merged FRIDAY project. Standard library only.

Run from anywhere:  python3 tools/check_project.py   (or: make project-check)
Exit code 0 = all checks passed. Each failure prints one line that says what to fix.
These checks do NOT compile Swift and do NOT run the app. They catch layout drift,
stale paths and broken wiring between the Swift app and the Python engine.
"""
from __future__ import annotations

import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
failures: list[str] = []


def fail(msg: str) -> None:
    failures.append(msg)


def check(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)


# 1. Required layout ---------------------------------------------------------
REQUIRED = [
    "project.yml", "Makefile", "README.md", "NOTICE.md", ".gitignore",
    "app/FRIDAY/FRIDAY.entitlements", "app/FRIDAY/App/FRIDAYApp.swift",
    "app/FRIDAY/Bridge/EngineManager.swift", "app/FRIDAY/Bridge/EngineProtocol.swift",
    "engine/friday_engine/__init__.py", "engine/friday_engine/bridge.py",
    "engine/friday_engine/remote.py", "engine/friday_engine/policy.py",
    "engine/friday_engine/task.py", "engine/friday_engine/llm/ollama.py",
    "engine/tests/conftest.py", "engine/pytest.ini",
    "engine/requirements.txt", "engine/requirements-adapters.txt", "engine/requirements-dev.txt",
    "engine/NOTICE.md", "engine/REUSE_MAP.md", "engine/ASR.md", "engine/TTS.md", "engine/WAKE_WORD.md",
    "docs/MAC_RUNTIME_CHECKLIST.md", "docs/VSCODE_GUIDE.md", "docs/ARCHITECTURE_AND_DEPENDENCIES.md",
    "docs/TEST_REPORT.md", "docs/UNVERIFIED_FEATURES.md",
    "tools/swift_syntax_check.py", "tools/check_project.py",
    ".vscode/settings.json", ".vscode/tasks.json", ".vscode/extensions.json",
]
for rel in REQUIRED:
    check((ROOT / rel).is_file(), f"missing required file: {rel}")

# 2. No duplicate trees or leftover copies ----------------------------------
check(not (ROOT / "FRIDAY").exists(), "nested FRIDAY/ folder exists; the app sources belong in app/FRIDAY only")
check(not (ROOT / "friday_engine").exists(), "top-level friday_engine/ exists; the engine belongs in engine/friday_engine only")
check(not (ROOT / "engine/friday_engine/observation_fakes.py").exists(),
      "test fake observation_fakes.py is inside the production package; it belongs in engine/tests")
check((ROOT / "engine/tests/observation_fakes.py").is_file(), "engine/tests/observation_fakes.py is missing")

# Swift basenames must be unique so that no two files silently shadow each other in review.
swift = sorted((ROOT / "app/FRIDAY").rglob("*.swift"))
names = [p.name for p in swift]
dupes = {n for n in names if names.count(n) > 1}
check(not dupes, f"duplicate Swift file names: {sorted(dupes)}")

# No single giant Swift file (the project rule is one concern per file).
for p in swift:
    lines = p.read_text(encoding="utf-8").count("\n")
    check(lines <= 900, f"{p.relative_to(ROOT)} has {lines} lines; split it by concern")

# 3. project.yml paths resolve -----------------------------------------------
yml = (ROOT / "project.yml").read_text(encoding="utf-8")
for needle in ["app/FRIDAY", "engine/friday_engine", "app/FRIDAY/FRIDAY.entitlements"]:
    check(needle in yml, f"project.yml does not reference {needle}")
for key in ["NSMicrophoneUsageDescription", "NSAppleEventsUsageDescription", "NSSpeechRecognitionUsageDescription"]:
    check(key in yml, f"project.yml is missing privacy key {key}")
check("CODE_SIGN_IDENTITY" in yml, "project.yml does not set CODE_SIGN_IDENTITY")

# 4. Swift <-> engine wiring ------------------------------------------------
eng_mgr = (ROOT / "app/FRIDAY/Bridge/EngineManager.swift").read_text(encoding="utf-8")
check('"-m", "friday_engine.bridge"' in eng_mgr,
      "EngineManager does not launch 'python -m friday_engine.bridge'")
check('friday_engine/__init__.py' in eng_mgr,
      "EngineManager does not verify the friday_engine package before launching")
app_model = (ROOT / "app/FRIDAY/Core/AppModel.swift").read_text(encoding="utf-8")
for flag in ["--remote-desktop", "--model", "--ollama-url"]:
    check(flag in app_model, f"AppModel does not pass {flag} to the engine")
check("resourceURL" in (ROOT / "app/FRIDAY/Core/AppSettings.swift").read_text(encoding="utf-8"),
      "engine folder is not resolved from the app bundle's Resources")

bridge_py = (ROOT / "engine/friday_engine/bridge.py").read_text(encoding="utf-8")
proto_py = re.search(r"PROTOCOL_VERSION\s*=\s*(\d+)", bridge_py)
proto_sw = re.search(r"static let version\s*=\s*(\d+)", (ROOT / "app/FRIDAY/Bridge/EngineProtocol.swift").read_text(encoding="utf-8"))
check(proto_py is not None, "PROTOCOL_VERSION not found in bridge.py")
check(proto_sw is not None, "`static let version` not found in EngineProtocol.swift")
if proto_py and proto_sw:
    check(proto_py.group(1) == proto_sw.group(1),
          f"protocol mismatch: bridge.py={proto_py.group(1)} EngineProtocol.swift={proto_sw.group(1)}")

for flag in ["--remote-desktop", "--model", "--ollama-url"]:
    check(flag in bridge_py, f"bridge.py does not define {flag}")

# The app must not depend on test-only code.
for p in (ROOT / "engine/friday_engine").rglob("*.py"):
    check("observation_fakes" not in p.read_text(encoding="utf-8"),
          f"{p.relative_to(ROOT)} imports test fakes")

# 5. Stale references ---------------------------------------------------------
STALE = [
    (r"cd FRIDAY && ", "old layout: run commands from the repo root (see docs/VSCODE_GUIDE.md)"),
    (r"FRIDAY/FRIDAY/", "old layout path FRIDAY/FRIDAY/; the sources are app/FRIDAY/"),
    (r"friday-engine/friday_engine", "old layout path friday-engine/; the engine is engine/"),
    (r"usr/bin/python3 shim", "old advice about a /usr/bin/python3 shim; the app detects Python"),
    (r"128 tests pass", "stale test count"),
    (r"\b56 tests\b", "stale test count"),
]
DOC_FILES = [ROOT / "README.md", ROOT / "NOTICE.md", ROOT / "Makefile", ROOT / "project.yml"]
DOC_FILES += [p for p in (ROOT / "docs").glob("*.md")]
DOC_FILES += [p for p in (ROOT / "engine").glob("*.md")]
for p in DOC_FILES:
    if not p.is_file():
        continue
    text = p.read_text(encoding="utf-8")
    for pat, why in STALE:
        if re.search(pat, text):
            fail(f"{p.relative_to(ROOT)}: {why} (pattern {pat!r})")

# 6. Python syntax compatibility ---------------------------------------------
# Parser-level check against Python 3.9 grammar. It does NOT prove library compatibility.
for p in list((ROOT / "engine").rglob("*.py")):
    if "__pycache__" in p.parts:
        continue
    try:
        ast.parse(p.read_text(encoding="utf-8"), filename=str(p), feature_version=(3, 9))
    except SyntaxError as e:
        fail(f"{p.relative_to(ROOT)}: not valid Python 3.9 syntax: {e.msg} at line {e.lineno}")

# 7. Plist and entitlements are well-formed XML if present ------------------
import xml.etree.ElementTree as ET  # noqa: E402
ent = ROOT / "app/FRIDAY/FRIDAY.entitlements"
if ent.is_file():
    try:
        ET.parse(ent)
    except ET.ParseError as e:
        fail(f"FRIDAY.entitlements is not valid XML: {e}")

# 8. Licence notices are still present ---------------------------------------
for rel in ["engine/NOTICE.md", "engine/friday_engine/adapters/NOTICE.md", "NOTICE.md"]:
    p = ROOT / rel
    check(p.is_file() and len(p.read_text(encoding="utf-8").strip()) > 0, f"licence notice missing or empty: {rel}")

if failures:
    print(f"project check FAILED ({len(failures)} problem(s)):")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print(f"project check passed: {len(REQUIRED)} required files, {len(swift)} Swift files, "
      f"protocol v{proto_py.group(1) if proto_py else '?'}, wiring and stale-path checks clean")

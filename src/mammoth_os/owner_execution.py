"""Approval-bound owner proposals validated in disposable, network-free containers.

Containers share the host kernel. This opt-in pilot is not a hostile-code VM,
and never changes the selected checkout, merges, or pushes. Separately approved
application creates a new local branch containing only the validated changes.
"""
from __future__ import annotations

import difflib
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mammoth_os.agent_loop.builtin_tools import (
    SKIP_DIRS,
    apply_exact_edits,
    safe_repo_path,
)

CONTRACT = "mammoth.owner-execution.v1"
PROFILES = {
    "python_unittest": ["python", "-m", "unittest", "discover", "-s", "tests", "-v"],
    "python_pytest": ["python", "-m", "pytest", "tests", "-q"],
    "node_test": ["node", "--test"],
    "ui_build": ["node", "/opt/mammoth-ui/validate.mjs", "build"],
    "ui_component": ["node", "/opt/mammoth-ui/validate.mjs", "component"],
    "ui_browser": ["node", "/opt/mammoth-ui/validate.mjs", "browser"],
}
FRONTEND_PROFILES = {"ui_build", "ui_component", "ui_browser"}
FRONTEND_MANIFESTS = {
    "ui/mad-architecht-command-center/package.json": "/opt/mammoth-ui/ui/package.json",
    "ui/mad-architecht-command-center/package-lock.json": "/opt/mammoth-ui/ui/package-lock.json",
    "package.json": "/opt/mammoth-ui/tests/package.json",
    "package-lock.json": "/opt/mammoth-ui/tests/package-lock.json",
}
BROWSER_TESTS = {
    "tests/atlas-workspace.spec.js", "tests/artifact-library.spec.js",
    "tests/document-uploads.spec.js", "tests/workspace-reliability.spec.js",
}
MAX_BYTES = 32 * 1024 * 1024
MAX_FILES = 3000
MAX_CHANGE_BYTES = 500_000
MAX_PATCH_BYTES = 1_000_000
MAX_BUNDLE_BYTES = 8 * 1024 * 1024
LOG_BYTES = 16_000
APPROVAL_TTL = 900
JOB_RE = re.compile(r"^exec-[a-f0-9]{24}$")
IMAGE_RE = re.compile(r"^(?:[a-zA-Z0-9./:_-]+@)?sha256:[a-f0-9]{64}$")


def validation_evidence(record: dict[str, Any]) -> dict[str, Any]:
    candidate = record.get("candidate", {})
    profile = record.get("profile")
    passed = candidate.get("passed") is True
    build_passed = candidate.get("build_passed", passed)
    return {
        "build": "passed" if build_passed and profile in {"ui_build", "ui_browser"} else
                 "failed" if candidate and profile in {"ui_build", "ui_browser"} else "not_tested",
        "behavior": "verified" if passed and profile == "ui_browser" else
                    "failed" if candidate and profile == "ui_browser" else "not_tested",
        "scope": "Declared regression tests within the workspace browser suite; not independent acceptance review."
                 if profile == "ui_browser" else "Selected profile only; browser interactions not tested.",
        "expected_behavior": record.get("acceptance", {}).get("expected_behavior", []),
        "regression_tests": record.get("acceptance", {}).get("regression_tests", []),
    }


def acceptance_contract(value: Any, changes: list[dict[str, Any]], files: dict[str, bytes],
                        profile: str) -> dict[str, Any]:
    interaction = any(change["path"].startswith("ui/") and change["path"].endswith((".jsx", ".tsx", ".css"))
                      for change in changes)
    if value is None and not interaction and profile != "ui_browser":
        return {}
    if (not isinstance(value, dict) or set(value) != {"expected_behavior", "regression_tests"}
            or any(not isinstance(value.get(key), list) or not 1 <= len(value[key]) <= 12
                   for key in ("expected_behavior", "regression_tests"))):
        raise ExecutionError("UI changes require acceptance.expected_behavior and acceptance.regression_tests lists.",
                             "acceptance_required")
    if any(not isinstance(text, str) or not text.strip() or len(text) > 1000
           for text in value["expected_behavior"]):
        raise ExecutionError("Expected behavior must contain bounded, nonempty descriptions.", "invalid_acceptance")
    candidate = changed_files(files, changes)
    if any(not isinstance(path, str) or path not in BROWSER_TESTS or path not in candidate
           for path in value["regression_tests"]):
        raise ExecutionError("Name existing regression test files covered by the workspace browser profile.",
                             "invalid_acceptance")
    if interaction and not any(change["path"] in value["regression_tests"] for change in changes):
        raise ExecutionError("UI interaction changes must include a regression-test edit in the declared test files.",
                             "regression_test_required")
    return {"expected_behavior": [text.strip() for text in value["expected_behavior"]],
            "regression_tests": list(dict.fromkeys(value["regression_tests"]))}


class ExecutionError(Exception):
    def __init__(self, message: str, code: str = "execution_failed", status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


class ExecutionLease:
    """OS-released exclusive lease; parallel API workers cannot reuse an approval."""
    def __init__(self, storage: Path, *, name: str = "worker.lock", blocking: bool = False):
        self.stream = (storage / name).open("a+b")
        self.stream.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except OSError as exc:
            self.stream.close()
            raise ExecutionError("Another owner validation is running.", "execution_busy", 409) from exc

    def close(self) -> None:
        if sys.platform == "win32":
            import msvcrt
            self.stream.seek(0)
            msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
        self.stream.close()


class ExecutionCancellation(threading.Event):
    def __init__(self, check):
        super().__init__()
        self.check = check

    def is_set(self) -> bool:
        return super().is_set() or self.check()


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def frontend_profile_reason(files: dict[str, bytes] | None, profile: str, readiness: dict[str, Any]) -> str:
    if files is None:
        return "Select an accessible repository to check frontend profile compatibility."
    manifests = readiness.get("frontend_manifests", {})
    required = list(FRONTEND_MANIFESTS) if profile == "ui_browser" else list(FRONTEND_MANIFESTS)[:2]
    for path in required:
        if path not in files:
            return f"Selected repository lacks {path}; this frontend profile targets the reviewed MammothOS workspace, not arbitrary apps."
        if path not in manifests:
            return "Pinned image has no verified frontend manifest evidence; review the image before using this repository."
        try:
            digest = fingerprint(json.loads(files[path]))
        except (ValueError, UnicodeDecodeError):
            return f"Selected repository has an invalid JSON manifest: {path}."
        if digest != manifests[path]:
            return f"Selected repository manifest differs from the reviewed image: {path}. A compatible operator-reviewed image is required."
    return ""


def git(root: Path, *args: str, input_bytes: bytes | None = None, index_path: Path | None = None) -> bytes:
    # Do not inherit git credentials, alternate object directories, or injected config.
    env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "TEMP", "TMP", "HOME") if key in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    if index_path is not None:
        env["GIT_INDEX_FILE"] = str(index_path)
    result = subprocess.run(
        ["git", "--no-pager", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false",
         "-c", "core.autocrlf=false", *args], cwd=root, env=env, capture_output=True, timeout=30, input=input_bytes, check=False,
    )
    if result.returncode:
        raise ExecutionError("Git snapshot operation failed: " + result.stderr.decode(errors="replace")[:400])
    return result.stdout


def head_sha(root: Path) -> str:
    value = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if not re.fullmatch(r"[a-f0-9]{40,64}", value):
        raise ExecutionError("Selected repository has no valid HEAD.", "invalid_repository")
    return value


def validate_changes(changes: Any, root: Path) -> list[dict[str, Any]]:
    if not isinstance(changes, list) or not 1 <= len(changes) <= 20:
        raise ExecutionError("Supply 1-20 explicit file changes.", "invalid_changes")
    normalized = []
    seen = set()
    size = 0
    for change in changes:
        if not isinstance(change, dict) or set(change) not in ({"path", "content"}, {"path", "delete"}):
            raise ExecutionError("Each resolved change requires path and content, or path and delete:true.", "invalid_changes")
        deletion = "delete" in change
        if deletion and change["delete"] is not True:
            raise ExecutionError("Deletion requires delete:true without content or edits.", "invalid_changes")
        rel, content = change["path"], change.get("content", "")
        if not isinstance(rel, str) or not isinstance(content, str) or "\x00" in rel or "\x00" in content:
            raise ExecutionError("Changes must contain text paths and text content.", "invalid_changes")
        rel = rel.replace("\\", "/")
        parts = rel.split("/")
        if (safe_repo_path(root, rel) is None or any(part in SKIP_DIRS for part in parts)
                or any(part in {"", ".", ".."} for part in parts)
                or any(ord(char) < 32 for char in rel)):
            raise ExecutionError(f"Path is not permitted: {rel}", "invalid_path")
        if rel.casefold() in seen:
            raise ExecutionError("Duplicate change paths are not permitted.", "invalid_changes")
        seen.add(rel.casefold())
        size += len(content.encode())
        normalized.append({"path": rel, "delete": True} if deletion else {"path": rel, "content": content})
    if size > MAX_CHANGE_BYTES:
        raise ExecutionError("Proposal exceeds the 500 KB change limit.", "too_large")
    return normalized


def snapshot(root: Path, sha: str) -> dict[str, bytes]:
    # Read objects, not the working tree. No checkout hooks, filters or submodules run.
    listing = git(root, "ls-tree", "-r", "-l", "-z", sha)
    entries = listing.split(b"\0")
    paths: list[tuple[str, str, int]] = []
    total = 0
    for entry in entries:
        if not entry:
            continue
        metadata, path = entry.split(b"\t", 1)
        mode, kind, oid, size = metadata.decode().split()
        rel = path.decode("utf-8", errors="strict")
        if any(part in SKIP_DIRS for part in rel.split("/")):
            continue
        if mode not in {"100644", "100755"} or kind != "blob":
            raise ExecutionError(f"Unsupported source entry {rel!r} (Git mode {mode}). "
                                 "Symlinks and submodules outside excluded directories are not supported.",
                                 "unsupported_snapshot")
        if safe_repo_path(root, rel) is None:
            continue
        length = int(size)
        total += length
        if total > MAX_BYTES or len(paths) >= MAX_FILES:
            raise ExecutionError("Repository snapshot exceeds 32 MB or 3000 files.", "too_large")
        paths.append((rel, oid, length))
    if not paths:
        raise ExecutionError("Selected revision has no permitted source files.", "empty_snapshot")
    data = io.BytesIO(git(root, "cat-file", "--batch", input_bytes="".join(oid + "\n" for _, oid, _ in paths).encode()))
    files = {}
    for rel, oid, length in paths:
        if data.readline().decode().split() != [oid, "blob", str(length)]:
            raise ExecutionError("Git object batch did not match the approved tree.", "invalid_snapshot")
        content = data.read(length)
        if len(content) != length or data.read(1) != b"\n":
            raise ExecutionError("Git snapshot was incomplete.", "invalid_snapshot")
        files[rel] = content
    return files


def resolve_changes(changes: Any, root: Path, files: dict[str, bytes]) -> list[dict[str, Any]]:
    if not isinstance(changes, list) or not 1 <= len(changes) <= 20:
        raise ExecutionError("Supply 1-20 explicit file changes.", "invalid_changes")
    resolved = []
    for change in changes:
        if not isinstance(change, dict) or set(change) not in ({"path", "content"}, {"path", "edits"}, {"path", "delete"}):
            raise ExecutionError("Each change requires path and exactly one of content, edits or delete:true.", "invalid_changes")
        # Validate paths before looking up or decoding any base content.
        rel = validate_changes([{"path": change["path"], "content": ""}], root)[0]["path"]
        if "delete" in change:
            if change["delete"] is not True or rel not in files:
                raise ExecutionError("Deletion requires delete:true and an existing permitted file in the frozen base.", "invalid_changes")
            resolved.append({"path": rel, "delete": True})
            continue
        if "content" in change:
            resolved.append({"path": rel, "content": change["content"]})
            continue
        if rel not in files:
            raise ExecutionError(f"{rel}: exact edits require a permitted file in the frozen base; use content for new files.",
                                 "edit_mismatch")
        try:
            original = files[rel].decode("utf-8")
            content = apply_exact_edits(original, change["edits"], rel)
        except (UnicodeDecodeError, ValueError) as exc:
            raise ExecutionError(str(exc), "edit_mismatch") from exc
        resolved.append({"path": rel, "content": content})
    return validate_changes(resolved, root)


def changed_files(files: dict[str, bytes], changes: list[dict[str, Any]]) -> dict[str, bytes]:
    result = dict(files)
    for change in changes:
        if change.get("delete") is True:
            if change["path"] not in result:
                raise ExecutionError("Deletion target is absent from the frozen base.", "invalid_changes")
            del result[change["path"]]
        else:
            result[change["path"]] = change["content"].encode()
    return result


def patch_text(before: dict[str, bytes], changes: list[dict[str, Any]]) -> str:
    chunks: list[str] = []
    for change in changes:
        rel = change["path"]
        deletion = change.get("delete") is True
        if deletion and rel not in before:
            raise ExecutionError("Deletion target is absent from the frozen base.", "invalid_changes")
        if deletion and before[rel] == b"":
            old_path, new_path = (json.dumps(prefix + rel, ensure_ascii=False) for prefix in ("a/", "b/"))
            chunks.append(f"diff --git {old_path} {new_path}\ndeleted file mode 100644\n")
            continue
        if not deletion and rel not in before and change["content"] == "":
            old_path, new_path = (json.dumps(prefix + rel, ensure_ascii=False) for prefix in ("a/", "b/"))
            chunks.append(f"diff --git {old_path} {new_path}\nnew file mode 100644\n")
            continue
        try:
            original = before.get(rel, b"").decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ExecutionError("Binary files cannot be changed by this text proposal.", "invalid_changes") from exc
        lines = difflib.unified_diff(
            original.splitlines(keepends=True), ("" if deletion else change["content"]).splitlines(keepends=True),
            fromfile=f"a/{rel}" if rel in before else "/dev/null", tofile="/dev/null" if deletion else f"b/{rel}",
        )
        chunks.extend(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
    return "".join(chunks)


class ContainerExecutor:
    def __init__(self, image: str, *, timeout: int = 60):
        self.image, self.timeout = image, timeout

    def readiness(self) -> dict[str, Any]:
        if not IMAGE_RE.fullmatch(self.image):
            return {"ready": False, "reason": "Set MAMMOTH_OWNER_EXEC_IMAGE to an operator-reviewed image@sha256:digest."}
        try:
            server = subprocess.run(["docker", "info", "--format", "{{.OSType}}"], capture_output=True, text=True, timeout=10, check=False)
            image = subprocess.run(["docker", "image", "inspect", self.image], capture_output=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return {"ready": False, "reason": "Docker daemon unavailable. Host fallback is forbidden."}
        if server.returncode or server.stdout.strip() != "linux" or image.returncode:
            return {"ready": False, "reason": "A Linux Docker daemon and the pinned local image are required; automatic image pulls are disabled."}
        name = "mammoth-owner-probe-" + uuid.uuid4().hex[:24]
        probe = (
            "import hashlib,importlib.util,json,os,re,shutil,subprocess,sys\n"
            "node=shutil.which('node')\n"
            "version=subprocess.run([node,'--version'],capture_output=True,text=True,timeout=3) if node else None\n"
            "match=re.match(r'^v([0-9]+)\\.',version.stdout) if version and version.returncode==0 else None\n"
            f"paths={FRONTEND_MANIFESTS!r}\n"
            "manifests={key:hashlib.sha256(json.dumps(json.load(open(path)),sort_keys=True,separators=(',',':')).encode()).hexdigest()"
            " for key,path in paths.items() if os.path.isfile(path)}\n"
            "print(json.dumps({'frontend_manifests':manifests,'python_unittest':sys.version_info>=(3,11,8),"
            "'python_pytest':sys.version_info>=(3,11,8) and importlib.util.find_spec('pytest') is not None,"
            "'node_test':sys.version_info>=(3,11,8) and bool(match and int(match.group(1))>=18),"
            "'ui_build':bool(match and int(match.group(1))>=22 and os.path.isfile('/opt/mammoth-ui/validate.mjs')),"
            "'ui_component':bool(match and int(match.group(1))>=22 and os.path.isfile('/opt/mammoth-ui/validate.mjs')),"
            "'ui_browser':bool(match and int(match.group(1))>=22 and os.path.isfile('/opt/mammoth-ui/browser-ready'))}))"
        )
        try:
            result = subprocess.run(
                ["docker", "run", "--rm", "--pull=never", "--name", name, "--network=none",
                 "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                 "--pids-limit=64", "--memory=256m", "--memory-swap=256m", "--cpus=1",
                 "--log-driver=none", "--env=PYTHONDONTWRITEBYTECODE=1",
                 "--entrypoint=python", self.image, "-I", "-c", probe],
                capture_output=True, text=True, timeout=15, check=False,
            )
            if result.returncode:
                return {"ready": False, "reason": "Pinned image runtime probe failed: " + result.stderr[:400]}
            profiles = json.loads(result.stdout)
            manifests = profiles.pop("frontend_manifests", {}) if isinstance(profiles, dict) else {}
            if not isinstance(profiles, dict) or set(profiles) != set(PROFILES) or any(type(value) is not bool for value in profiles.values()):
                return {"ready": False, "reason": "Pinned image runtime probe returned invalid profile evidence."}
            if (not isinstance(manifests, dict) or not set(manifests) <= set(FRONTEND_MANIFESTS)
                    or any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value)
                           for value in manifests.values())):
                return {"ready": False, "reason": "Pinned image runtime probe returned invalid frontend manifest evidence."}
            return {"ready": profiles["python_unittest"], "profiles": profiles, "image": self.image,
                    "frontend_manifests": manifests,
                    "reason": "Pinned Linux image runtime checked; profile availability does not verify repository dependencies."
                    if profiles["python_unittest"] else "Pinned image requires Python 3.11.8+ for the archive launcher."}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            return {"ready": False, "reason": f"Pinned image runtime probe failed: {exc}"}
        finally:
            try:
                removed = subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=15, check=False)
            except (OSError, subprocess.SubprocessError) as exc:
                raise ExecutionError(f"Runtime probe cleanup failed: {exc}", "cleanup_failed", 503) from exc
            if removed.returncode and "No such container" not in removed.stderr:
                raise ExecutionError("Runtime probe cleanup failed; operator intervention required.", "cleanup_failed", 503)

    def run(self, files: dict[str, bytes], profile: str, cancelled: threading.Event, *, container_name: str) -> dict[str, Any]:
        readiness = self.readiness()
        if not readiness["ready"]:
            raise ExecutionError(readiness["reason"], "isolation_unavailable", 503)
        if readiness["profiles"].get(profile) is not True:
            raise ExecutionError(f"Profile {profile!r} is unavailable in the pinned image. "
                                 "Use an available profile or an operator-reviewed image containing its tools.",
                                 "profile_unavailable", 409)
        if profile in FRONTEND_PROFILES:
            reason = frontend_profile_reason(files, profile, readiness)
            if reason:
                raise ExecutionError(reason, "profile_repository_mismatch", 409)
        if not re.fullmatch(r"mammoth-owner-exec-[a-f0-9]{24}-(baseline|candidate)", container_name):
            raise ExecutionError("Invalid isolated container identity.", "invalid_execution")
        name = container_name
        frontend = profile in FRONTEND_PROFILES
        timeout = max(self.timeout, 600) if profile == "ui_browser" else self.timeout
        memory, work_mb, tmp_mb, pids = ((1024, 256, 256, 256) if profile == "ui_browser" else
                                       (768, 128, 128, 192) if frontend else (256, 64, 16, 64))
        started = time.monotonic()
        # The only host mount is read-only. Test code writes exclusively to bounded tmpfs.
        with tempfile.TemporaryDirectory(prefix="mammoth-exec-input-") as folder:
            directory = Path(folder)
            archive = directory / "source.tar"
            with tarfile.open(archive, "w") as stream:
                for rel, data in files.items():
                    info = tarfile.TarInfo(rel)
                    info.size, info.mode = len(data), 0o644
                    stream.addfile(info, io.BytesIO(data))
            archive.chmod(0o644)
            # Image entrypoint is ignored; this trusted launcher copies our vetted archive.
            launcher = (
                "import os,tarfile;"
                "tarfile.open('/input/source.tar').extractall('/work',filter='data');"
                "os.chdir('/work');os.execvp(" + repr(PROFILES[profile][0]) + "," + repr(PROFILES[profile]) + ")"
            )
            command = [
                "docker", "run", "--rm", "--init", "--pull=never", "--name", name, "--network=none",
                "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--user=65534:65534", f"--pids-limit={pids}", f"--memory={memory}m", f"--memory-swap={memory}m",
                "--cpus=1", "--ulimit=nofile=1024:1024" if frontend else "--ulimit=nofile=256:256",
                "--ulimit=fsize=67108864:67108864" if profile == "ui_browser" else "--ulimit=fsize=16777216:16777216",
                "--log-driver=none", f"--tmpfs=/work:rw,nosuid,nodev,size={work_mb}m,mode=1777",
                f"--tmpfs=/tmp:rw,noexec,nosuid,nodev,size={tmp_mb}m,mode=1777",
                "--mount", f"type=bind,source={archive},target=/input/source.tar,readonly",
                "--workdir=/work", "--env=HOME=/tmp", "--env=PYTHONDONTWRITEBYTECODE=1",
                "--entrypoint=python", self.image, "-I", "-c", launcher,
            ]
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            output = bytearray()
            truncated = threading.Event()

            def drain() -> None:
                stdout = proc.stdout
                if stdout is None:
                    return
                for chunk in iter(lambda: stdout.read(4096), b""):
                    room = max(0, LOG_BYTES - len(output))
                    output.extend(chunk[:room])
                    if len(chunk) > room:
                        truncated.set()

            reader = threading.Thread(target=drain, daemon=True)
            reader.start()
            reason = ""
            cleanup_error = ""
            try:
                while proc.poll() is None:
                    if cancelled.is_set():
                        reason = "cancelled"
                        break
                    if time.monotonic() - started >= timeout:
                        reason = "timeout"
                        break
                    time.sleep(0.05)
            finally:
                # Always stop exactly this container, never by broad process/container name.
                try:
                    removed = subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=15, check=False)
                    if removed.returncode and "No such container" not in removed.stderr:
                        cleanup_error = "Container cleanup failed; operator intervention required."
                except (OSError, subprocess.SubprocessError) as exc:
                    cleanup_error = f"Container cleanup failed; operator intervention required: {exc}"
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=10)
                    reader.join(timeout=5)
                    if proc.stdout:
                        proc.stdout.close()
            log = output.decode(errors="replace")
            # unittest returns zero when it discovers no tests: that is not verification.
            collected = profile != "python_unittest" or bool(re.search(r"Ran [1-9][0-9]* tests?", log))
            if profile == "node_test":
                collected = bool(re.search(r"(?:# tests |ℹ tests )[1-9][0-9]*", log))
            if profile == "python_pytest":
                collected = bool(re.search(r"[1-9][0-9]* passed", log))
            if profile == "ui_component":
                collected = "MAMMOTH_UI_COMPONENT_PASSED:" in log
            if profile == "ui_build":
                collected = "MAMMOTH_UI_BUILD_PASSED" in log
            if profile == "ui_browser":
                collected = "MAMMOTH_UI_BROWSER_PASSED" in log and "MAMMOTH_UI_BUILD_PASSED" in log
            passed = proc.returncode == 0 and collected and not reason and not cleanup_error
            test_results = dict(re.findall(r"^test\S+ \(([^)\r\n]+)\) \.\.\. (ok|FAIL|ERROR|skipped[^\r\n]*)$", log, re.MULTILINE))
            if profile == "ui_browser":
                markers = re.findall(r"^MAMMOTH_UI_BROWSER_TEST_RESULTS:(\{[^\r\n]*\})$", log, re.MULTILINE)
                if markers:
                    try:
                        test_results = json.loads(markers[-1])
                    except json.JSONDecodeError as exc:
                        raise ExecutionError("Browser result identity evidence is invalid.", "invalid_evidence") from exc
                    if (not isinstance(test_results, dict)
                            or any(not re.fullmatch(r"[a-f0-9]{24}", key) or value not in {"ok", "FAIL"}
                                   for key, value in test_results.items())):
                        raise ExecutionError("Browser result identity evidence is invalid.", "invalid_evidence")
                if not test_results:
                    passed = False
            return {"passed": passed, "returncode": proc.returncode, "log": log,
                    "build_passed": "MAMMOTH_UI_BUILD_PASSED" in log if frontend else False,
                    "test_results": test_results,
                    "log_truncated": truncated.is_set(), "tests_detected": collected,
                    "failure_code": reason or ("cleanup_failed" if cleanup_error else "" if passed else "checks_failed"),
                    "error": cleanup_error, "duration_ms": round((time.monotonic() - started) * 1000),
                    "profile": profile, "command": PROFILES[profile], "image": self.image, "isolation": "docker"}


class OwnerExecution:
    def __init__(self, storage: Path, executor: ContainerExecutor, *, enabled: bool = False,
                 frontend_executor: ContainerExecutor | None = None):
        self.storage, self.executor, self.enabled = storage, executor, enabled
        self.frontend_executor = frontend_executor
        self.lock = threading.RLock()
        self.active: dict[str, threading.Event] = {}
        self.recovery_error = ""
        self.storage.mkdir(parents=True, exist_ok=True)
        # Never resume processes or reuse an approval after a worker restart.
        try:
            lease = ExecutionLease(storage)
        except ExecutionError:
            lease = None  # A live worker owns the records; do not recover its jobs.
        if lease:
            try:
                self._recover()
            finally:
                lease.close()

    def _recover(self) -> None:
        for path in self.storage.glob("exec-*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self.recovery_error = "An execution record is unreadable; owner execution is blocked until operator repair."
                continue
            if (not isinstance(record, dict) or record.get("id") != path.stem
                    or not JOB_RE.fullmatch(path.stem) or not isinstance(record.get("owner_id"), str)
                    or not isinstance(record.get("root"), str)
                    or not isinstance(record.get("status"), str)
                    or record.get("status") not in {"pending_approval", "running", "validated", "failed", "cancelled"}):
                self.recovery_error = "An execution record has invalid metadata; owner execution is blocked until operator repair."
                continue
            application = record.get("application", {})
            if application.get("status") == "applying":
                try:
                    self._recover_application(record)
                except (ExecutionError, OSError, subprocess.SubprocessError) as exc:
                    self.recovery_error = f"Branch application recovery failed; owner execution is blocked: {exc}"
                self._save(record)
            if record.get("status") != "running" and record.get("failure_code") != "cleanup_failed":
                continue
            for phase in ("baseline", "candidate"):
                try:
                    removed = subprocess.run(["docker", "rm", "-f", f"mammoth-owner-{record['id']}-{phase}"],
                                             capture_output=True, text=True, timeout=15, check=False)
                    if removed.returncode and "No such container" not in removed.stderr:
                        self.recovery_error = "Restart recovery could not stop an isolated container; owner execution is blocked."
                except (OSError, subprocess.TimeoutExpired):
                    self.recovery_error = "Restart recovery requires Docker to stop interrupted containers; owner execution is blocked."
            record.update(status="failed", error=self.recovery_error or "Worker restarted; inspect execution evidence before retrying.",
                          failure_code="cleanup_failed" if self.recovery_error else "worker_restart")
            try:
                self._cleanup_worktree(record)
            except (ExecutionError, OSError) as exc:
                self.recovery_error = f"Restart worktree cleanup failed; owner execution is blocked: {exc}"
                record.update(error=self.recovery_error, failure_code="cleanup_failed")
            self._save(record)

    def _cleanup_worktree(self, record: dict[str, Any]) -> None:
        if not record.get("worktree"):
            return
        expected = self.storage.resolve() / "worktrees" / record["id"] / "proposal"
        if Path(record["worktree"]) != expected:
            raise ExecutionError("Unexpected worktree recovery path.", "cleanup_failed")
        entries = git(Path(record["root"]), "worktree", "list", "--porcelain", "-z").split(b"\0")
        registered = any(Path(entry[9:].decode()) == expected for entry in entries if entry.startswith(b"worktree "))
        if registered:
            git(Path(record["root"]), "worktree", "remove", "--force", str(expected))
        elif expected.exists():
            expected.rmdir()
        if expected.parent.exists():
            expected.parent.rmdir()

    def _path(self, job_id: str) -> Path:
        if not JOB_RE.fullmatch(job_id):
            raise ExecutionError("Execution not found.", "not_found", 404)
        return self.storage / f"{job_id}.json"

    def _save(self, record: dict[str, Any]) -> None:
        path = self._path(record["id"])
        lease = ExecutionLease(self.storage, name="state.lock", blocking=True)
        try:
            if path.exists():
                previous = json.loads(path.read_text(encoding="utf-8"))
                if previous["status"] == "cancelled" and record.get("failure_code") != "cleanup_failed":
                    record["status"] = "cancelled"
                elif record["status"] == "cancelled" and previous["status"] not in {"pending_approval", "running"}:
                    record.clear()
                    record.update(previous)
            record["updated_at"] = stamp()
            temporary = path.with_suffix(f".tmp-{uuid.uuid4().hex}")
            temporary.write_text(json.dumps(record, indent=2), encoding="utf-8")
            os.replace(temporary, path)
        finally:
            lease.close()

    def _load(self, job_id: str, user_id: str) -> dict[str, Any]:
        path = self._path(job_id)
        if not path.exists():
            raise ExecutionError("Execution not found.", "not_found", 404)
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ExecutionError("Execution record is unreadable; operator repair is required.", "storage_failed", 503) from exc
        if (not isinstance(record, dict) or record.get("id") != job_id or not isinstance(record.get("owner_id"), str)
                or not isinstance(record.get("status"), str)
                or record["status"] not in {"pending_approval", "running", "validated", "failed", "cancelled"}):
            raise ExecutionError("Execution record has invalid metadata; operator repair is required.", "storage_failed", 503)
        if record["owner_id"] != user_id:
            raise ExecutionError("Execution not found.", "not_found", 404)
        return record

    @staticmethod
    def public(record: dict[str, Any]) -> dict[str, Any]:
        return {**{key: value for key, value in record.items()
                   if key not in {"root", "changes", "snapshot_digest", "worktree"}},
                "validation_evidence": validation_evidence(record)}

    def _executor(self, profile: str) -> ContainerExecutor:
        if profile in FRONTEND_PROFILES:
            if self.frontend_executor is None:
                raise ExecutionError("Frontend validation image is not configured.", "profile_unavailable", 409)
            return self.frontend_executor
        return self.executor

    def capabilities(self, root: Path | None = None) -> dict[str, Any]:
        isolation: dict[str, Any] = ({"ready": False, "reason": self.recovery_error} if self.recovery_error else
                     self.executor.readiness() if self.enabled else {"ready": False, "reason": "Owner execution pilot is disabled."})
        frontend: dict[str, Any] = (self.frontend_executor.readiness() if self.enabled and not self.recovery_error and self.frontend_executor
                    else {"ready": False, "reason": "Frontend validation image is not configured or execution is disabled."})
        profiles = {name: bool((frontend if name in FRONTEND_PROFILES else isolation).get("profiles", {}).get(name))
                    for name in PROFILES}
        base_sha = head_sha(root) if root is not None else None
        files = snapshot(root, base_sha) if root is not None and any(profiles[name] for name in FRONTEND_PROFILES) else None
        reasons = {}
        for name in PROFILES:
            if not profiles[name]:
                source = frontend if name in FRONTEND_PROFILES else isolation
                reasons[name] = (
                    source.get("reason") if not source.get("ready")
                    else f"Profile {name} is not available in the reviewed image."
                ) or f"Profile {name} is unavailable."
        for name in FRONTEND_PROFILES:
            if profiles[name]:
                reason = frontend_profile_reason(files, name, frontend)
                if reason:
                    profiles[name] = False
                    reasons[name] = reason
        frontend = {**frontend, "profiles": {name: profiles[name] for name in FRONTEND_PROFILES},
                    "profile_reasons": reasons}
        if frontend.get("ready") and any(profiles[name] for name in FRONTEND_PROFILES) and not isolation.get("ready"):
            isolation = {**isolation, "ready": True,
                         "reason": "Frontend image is ready. Standard profiles unavailable: " + isolation["reason"]}
        isolation = {**isolation, "profiles": profiles, "profile_reasons": reasons}
        return {"contract": CONTRACT, "enabled": self.enabled,
                 **({"base_sha": base_sha} if base_sha is not None else {}),
                "profiles": list(PROFILES), "limits": {"timeout_s": self.executor.timeout, "memory_mb": 256,
                    "snapshot_bytes": MAX_BYTES, "files": MAX_FILES, "change_bytes": MAX_CHANGE_BYTES, "patch_bytes": MAX_PATCH_BYTES},
                "isolation": isolation, "frontend_isolation": frontend,
                "frontend_limits": {"memory_mb": 768, "work_mb": 128, "tmp_mb": 128, "pids": 192,
                                    "timeout_s": self.frontend_executor.timeout if self.frontend_executor else 120},
                "browser_limits": {"memory_mb": 1024, "work_mb": 256, "tmp_mb": 256, "pids": 256,
                                   "file_bytes": 64 * 1024 * 1024,
                                   "timeout_s": max(self.frontend_executor.timeout, 600) if self.frontend_executor else 600},
                "approved_application": "new_local_branch", "automatic_merge": False,
                "automatic_push": False, "benchmark_gated_autonomy": False}

    @staticmethod
    def _application_digest(record: dict[str, Any]) -> str:
        application = record["application"]
        return fingerprint({"operation": "create_owner_branch", "execution_id": record["id"],
                            "validation_digest": record["approval_digest"], "branch": application["branch"],
                            "expires_at": application["expires_at"], "candidate": record["candidate"]})

    def _recover_application(self, record: dict[str, Any]) -> None:
        application = record["application"]
        expected_branch = f"mammoth/owner/{record['id']}"
        if application.get("branch") != expected_branch:
            raise ExecutionError("Unexpected application branch.", "invalid_application")
        refs = git(Path(record["root"]), "for-each-ref", "--format=%(refname) %(objectname)",
                   f"refs/heads/{expected_branch}").decode().splitlines()
        expected = f"refs/heads/{expected_branch} {application.get('commit_sha', '')}"
        if expected in refs and application.get("commit_sha"):
            application.update(status="applied", recovered_at=stamp())
        else:
            application.update(status="failed", error="Application interrupted; no matching branch was confirmed. Prepare a new proposal.")

    def apply(self, job_id: str, user_id: str, root: Path, approval_digest: str) -> dict[str, Any]:
        if not self.enabled or self.recovery_error:
            raise ExecutionError(self.recovery_error or "Owner execution pilot is disabled.", "application_unavailable", 503)
        with self.lock:
            lease = ExecutionLease(self.storage)
            try:
                self._recover()
                if self.recovery_error:
                    raise ExecutionError(self.recovery_error, "cleanup_failed", 503)
                record = self._load(job_id, user_id)
                application = record.get("application", {})
                if (record["root"] != str(root) or record["status"] != "validated"
                        or record.get("candidate", {}).get("passed") is not True or record.get("regression") is True
                        or record["image"] != self._executor(record["profile"]).image or application.get("status") != "ready"
                        or time.time() > application.get("expires_at", 0)
                        or approval_digest != application.get("approval_digest")
                        or approval_digest != self._application_digest(record)):
                    raise ExecutionError("Application approval is expired, mismatched, unavailable, or already used.", "stale_application", 409)
                digest_keys: tuple[str, ...] = ("repo", "base_sha", "profile", "changes", "image", "snapshot_digest")
                if "acceptance" in record:
                    digest_keys += ("acceptance",)
                if record["approval_digest"] != fingerprint({key: record[key] for key in digest_keys}):
                    raise ExecutionError("Validated proposal changed.", "stale_application", 409)
                if head_sha(root) != record["base_sha"]:
                    raise ExecutionError("Repository HEAD changed. Validate and approve a new proposal.", "stale_base", 409)
                files = snapshot(root, record["base_sha"])
                if fingerprint({k: hashlib.sha256(v).hexdigest() for k, v in files.items()}) != record["snapshot_digest"]:
                    raise ExecutionError("Approved snapshot changed.", "stale_application", 409)
                changes = validate_changes(record["changes"], root)
                patch = patch_text(files, changes)
                if patch != record["patch"]:
                    raise ExecutionError("Approved patch changed.", "stale_application", 409)
                branch = f"mammoth/owner/{job_id}"
                if application["branch"] != branch:
                    raise ExecutionError("Application target changed.", "stale_application", 409)
                application.update(status="applying", approved_at=stamp())
                self._save(record)
                try:
                    # A private index preserves the full base tree without checkout filters,
                    # hooks, user index changes, or execution of repository code.
                    with tempfile.TemporaryDirectory(prefix="mammoth-owner-index-") as directory:
                        index = Path(directory) / "index"
                        git(root, "read-tree", record["base_sha"], index_path=index)
                        git(root, "apply", "--cached", "--whitespace=nowarn", "-", input_bytes=patch.encode(), index_path=index)
                        tree = git(root, "write-tree", index_path=index).decode().strip()
                        commit = git(root, "-c", "user.name=Mammoth owner-approved changes",
                                     "-c", "user.email=owner-approval@mammoth.invalid", "commit-tree", tree,
                                     "-p", record["base_sha"], input_bytes=f"Apply owner-approved proposal {job_id}\n".encode()).decode().strip()
                    application["commit_sha"] = commit
                    self._save(record)  # Durable intent precedes the atomic, create-only ref.
                    if head_sha(root) != record["base_sha"]:
                        raise ExecutionError("Repository HEAD changed during application.", "stale_base", 409)
                    git(root, "update-ref", f"refs/heads/{branch}", commit, "0" * len(commit))
                    application.update(status="applied", applied_at=stamp())
                    self._save(record)
                except (ExecutionError, OSError, subprocess.SubprocessError) as exc:
                    # The ref may have been created before a storage/process failure.
                    # Keep durable 'applying' intent so restart recovery can reconcile it.
                    raise ExecutionError(f"Branch application did not finish cleanly; inspect saved execution before retrying: {exc}",
                                         "application_failed", 503) from exc
                return self.public(record)
            finally:
                lease.close()

    def export_branch(self, job_id: str, user_id: str, root: Path, expected_commit: str) -> dict[str, Any]:
        """Export only the approved commit; the recipient must already have its base."""
        if not self.enabled or self.recovery_error:
            raise ExecutionError(self.recovery_error or "Owner execution pilot is disabled.", "export_unavailable", 503)
        with self.lock:
            lease = ExecutionLease(self.storage)
            try:
                record = self._load(job_id, user_id)
                application = record.get("application", {})
                branch = f"mammoth/owner/{job_id}"
                base, commit = record.get("base_sha"), application.get("commit_sha")
                if (record["root"] != str(root) or record["status"] != "validated"
                        or record.get("candidate", {}).get("passed") is not True or record.get("regression") is True
                        or application.get("status") != "applied" or application.get("branch") != branch
                        or not isinstance(commit, str) or re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit) is None
                        or commit != expected_commit
                        or not isinstance(base, str) or re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", base) is None):
                    raise ExecutionError("Applied commit no longer matches this export request.", "stale_export", 409)
                ref = f"refs/heads/{branch}"
                if (git(root, "rev-parse", "--verify", ref).decode().strip() != commit
                        or git(root, "rev-list", "--parents", "-n", "1", commit).decode().split() != [commit, base]):
                    raise ExecutionError("Applied branch moved or its parent changed.", "stale_export", 409)
                keys = ("repo", "base_sha", "profile", "changes", "image", "snapshot_digest")
                if "acceptance" in record:
                    keys += ("acceptance",)
                if record["approval_digest"] != fingerprint({key: record[key] for key in keys}):
                    raise ExecutionError("Approved proposal changed.", "stale_export", 409)
                files = snapshot(root, base)
                if fingerprint({key: hashlib.sha256(value).hexdigest() for key, value in files.items()}) != record["snapshot_digest"]:
                    raise ExecutionError("Approved base changed.", "stale_export", 409)
                patch = patch_text(files, validate_changes(record["changes"], root))
                if patch != record["patch"]:
                    raise ExecutionError("Approved patch changed.", "stale_export", 409)
                with tempfile.TemporaryDirectory(prefix="mammoth-branch-export-") as directory:
                    index = Path(directory) / "index"
                    git(root, "read-tree", base, index_path=index)
                    git(root, "apply", "--cached", "--whitespace=nowarn", "-", input_bytes=patch.encode(), index_path=index)
                    tree = git(root, "write-tree", index_path=index).decode().strip()
                    if git(root, "rev-parse", f"{commit}^{{tree}}").decode().strip() != tree:
                        raise ExecutionError("Applied tree differs from the approved patch.", "stale_export", 409)
                    bundle = Path(directory) / "approved.bundle"
                    version = "--version=3" if len(commit) == 64 else "--version=2"
                    git(root, "bundle", "create", version, str(bundle), ref, f"^{base}")
                    if not 0 < bundle.stat().st_size <= MAX_BUNDLE_BYTES:
                        raise ExecutionError("Approved bundle exceeds the export size limit.", "export_too_large", 413)
                    # Check the packed tip, not only the mutable branch before packing.
                    heads = git(root, "bundle", "list-heads", str(bundle)).decode().splitlines()
                    if heads != [f"{commit} {ref}"]:
                        raise ExecutionError("Branch moved during export.", "stale_export", 409)
                    git(root, "bundle", "verify", str(bundle))
                    data = bundle.read_bytes()
                return {"contract": "mammoth.owner-branch-export.v1", "execution_id": job_id,
                        "repo": record["repo"], "branch": branch, "base_sha": base, "commit_sha": commit,
                        "filename": f"{job_id}.bundle", "size_bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(), "encoding": "base64",
                        "bundle_base64": base64.b64encode(data).decode("ascii"),
                        "requires_base": True, "automatic_push": False}
            except (OSError, subprocess.SubprocessError) as exc:
                raise ExecutionError("Branch export failed; no bundle was delivered.", "export_failed", 503) from exc
            finally:
                lease.close()

    def prepare(self, root: Path, repo_ref: str, user_id: str, changes: Any, *, base_sha: str, profile: str,
                acceptance: Any = None) -> dict[str, Any]:
        if not self.enabled:
            raise ExecutionError("Owner execution pilot is disabled.", "execution_disabled", 503)
        if self.recovery_error:
            raise ExecutionError(self.recovery_error, "cleanup_failed", 503)
        if not isinstance(profile, str) or profile not in PROFILES:
            raise ExecutionError("Unknown approved test profile.", "invalid_profile")
        executor = self._executor(profile)
        readiness = executor.readiness()
        if not readiness["ready"]:
            raise ExecutionError(readiness["reason"], "isolation_unavailable", 503)
        if readiness["profiles"].get(profile) is not True:
            raise ExecutionError(f"Profile {profile!r} is unavailable in the pinned image; no proposal was frozen.",
                                 "profile_unavailable", 409)
        if head_sha(root) != base_sha:
            raise ExecutionError("Repository HEAD changed. Prepare a new proposal.", "stale_base", 409)
        files = snapshot(root, base_sha)
        normalized = resolve_changes(changes, root, files)
        if profile in FRONTEND_PROFILES:
            for content in (files, changed_files(files, normalized)):
                reason = frontend_profile_reason(content, profile, readiness)
                if reason:
                    raise ExecutionError(reason, "profile_repository_mismatch", 409)
        acceptance = acceptance_contract(acceptance, normalized, files, profile)
        patch = patch_text(files, normalized)
        if not patch:
            raise ExecutionError("Proposal makes no changes.", "empty_patch")
        if len(patch.encode()) > MAX_PATCH_BYTES:
            raise ExecutionError("Rendered patch exceeds the 1 MB evidence limit.", "too_large")
        record = {
            "contract": CONTRACT, "id": "exec-" + uuid.uuid4().hex[:24], "owner_id": user_id,
            "root": str(root), "repo": repo_ref, "base_sha": base_sha, "profile": profile,
            "changes": normalized, "acceptance": acceptance, "patch": patch, "snapshot_digest": fingerprint({k: hashlib.sha256(v).hexdigest() for k, v in files.items()}),
            "image": executor.image, "status": "pending_approval", "created_at": stamp(),
            "expires_at": time.time() + APPROVAL_TTL,
        }
        record["approval_digest"] = fingerprint({key: record[key] for key in ("repo", "base_sha", "profile", "changes", "acceptance", "image", "snapshot_digest")})
        with self.lock:
            self._save(record)
        return self.public(record)

    def get(self, job_id: str, user_id: str) -> dict[str, Any]:
        with self.lock:
            return self.public(self._load(job_id, user_id))

    def cancel(self, job_id: str, user_id: str) -> dict[str, Any]:
        with self.lock:
            record = self._load(job_id, user_id)
            if record["status"] in {"pending_approval", "running"}:
                record["status"] = "cancelled"
                self._save(record)
                if job_id in self.active:
                    self.active[job_id].set()
            return self.public(record)

    def execute(self, job_id: str, user_id: str, root: Path, approval_digest: str, *,
                on_started: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        if not self.enabled:
            raise ExecutionError("Owner execution pilot is disabled.", "execution_disabled", 503)
        if self.recovery_error:
            raise ExecutionError(self.recovery_error, "cleanup_failed", 503)
        with self.lock:
            record = self._load(job_id, user_id)
            if (record["status"] != "pending_approval" or record["approval_digest"] != approval_digest
                    or record["root"] != str(root) or record["image"] != self._executor(record["profile"]).image
                    or time.time() > record["expires_at"]):
                raise ExecutionError("Approval is expired, mismatched, or already used.", "stale_approval", 409)
            if self.active:
                raise ExecutionError("Another owner validation is running; retry after it finishes.", "execution_busy", 409)
            if head_sha(root) != record["base_sha"]:
                raise ExecutionError("Repository HEAD changed. Prepare and approve a new proposal.", "stale_base", 409)
            readiness = self._executor(record["profile"]).readiness()
            if not readiness["ready"]:
                raise ExecutionError(readiness["reason"], "isolation_unavailable", 503)
            lease = ExecutionLease(self.storage)
            try:
                self._recover()
                if self.recovery_error:
                    raise ExecutionError(self.recovery_error, "cleanup_failed", 503)
                # Another worker may have completed this approval while we probed Docker.
                record = self._load(job_id, user_id)
                if (record["status"] != "pending_approval" or record["approval_digest"] != approval_digest
                        or record["root"] != str(root) or record["image"] != self._executor(record["profile"]).image
                        or time.time() > record["expires_at"]):
                    raise ExecutionError("Approval is expired, mismatched, or already used.", "stale_approval", 409)
                record.update(status="running", approved_at=stamp())
                cancelled = ExecutionCancellation(lambda: self._load(job_id, user_id)["status"] == "cancelled")
                self.active[job_id] = cancelled
                self._save(record)
            except (ExecutionError, OSError, json.JSONDecodeError):
                self.active.pop(job_id, None)
                lease.close()
                raise
        worktree = None
        started = time.monotonic()
        try:
            if on_started:
                on_started(self.public(record))
            # Worktrees hold proposals only; no repository code executes on the host.
            worktree = self.storage.resolve() / "worktrees" / job_id / "proposal"
            record["worktree"] = str(worktree)
            self._save(record)
            worktree.parent.mkdir(parents=True)
            git(root, "worktree", "add", "--detach", "--no-checkout", str(worktree), record["base_sha"])
            files = snapshot(root, record["base_sha"])
            if fingerprint({k: hashlib.sha256(v).hexdigest() for k, v in files.items()}) != record["snapshot_digest"]:
                raise ExecutionError("Snapshot changed since approval.", "stale_approval", 409)
            # Populate manually, bypassing Git checkout filters and hooks.
            for rel, data in files.items():
                target = safe_repo_path(worktree, rel)
                if target is None:
                    raise ExecutionError("Unsafe worktree path.", "invalid_path")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            candidate = changed_files(files, record["changes"])
            for change in record["changes"]:
                target = safe_repo_path(worktree, change["path"])
                if target is None:
                    raise ExecutionError("Unsafe proposal path.", "invalid_path")
                if change.get("delete") is True:
                    target.unlink()
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(change["content"], encoding="utf-8", newline="")
            if sum(map(len, candidate.values())) > MAX_BYTES or len(candidate) > MAX_FILES:
                raise ExecutionError("Candidate exceeds snapshot limits.", "too_large")
            record["baseline"] = self._executor(record["profile"]).run(files, record["profile"], cancelled, container_name=f"mammoth-owner-{job_id}-baseline")
            if record["baseline"].get("failure_code") == "cleanup_failed":
                raise ExecutionError(record["baseline"]["error"], "cleanup_failed")
            if cancelled.is_set():
                record["status"] = "cancelled"
            else:
                record["candidate"] = self._executor(record["profile"]).run(candidate, record["profile"], cancelled, container_name=f"mammoth-owner-{job_id}-candidate")
                if record["candidate"].get("failure_code") == "cleanup_failed":
                    raise ExecutionError(record["candidate"]["error"], "cleanup_failed")
                record["status"] = "cancelled" if cancelled.is_set() else "validated" if record["candidate"]["passed"] else "failed"
                baseline_tests = record["baseline"].get("test_results", {})
                candidate_tests = record["candidate"].get("test_results", {})
                record["regression"] = (record["baseline"]["passed"] and not record["candidate"]["passed"]) or any(
                    outcome == "ok" and candidate_tests.get(name) != "ok" for name, outcome in baseline_tests.items())
            if head_sha(root) != record["base_sha"]:
                record.update(status="failed", failure_code="stale_base", error="Repository changed while validation ran; results cannot approve applying this patch.")
        except (ExecutionError, OSError, subprocess.SubprocessError) as exc:
            record.update(status="failed", error=str(exc)[:500], failure_code=getattr(exc, "code", "execution_failed"))
        finally:
            if worktree is not None:
                try:
                    self._cleanup_worktree(record)
                except (ExecutionError, OSError) as exc:
                    record.update(status="failed", failure_code="cleanup_failed", error=f"Worktree cleanup failed: {exc}")
            record["duration_ms"] = round((time.monotonic() - started) * 1000)
            try:
                with self.lock:
                    if record.get("failure_code") == "cleanup_failed":
                        self.recovery_error = record["error"]
                    elif self._load(job_id, user_id)["status"] == "cancelled":
                        record["status"] = "cancelled"
                    if record["status"] == "validated" and not record.get("regression"):
                        record["application"] = {"status": "ready", "branch": f"mammoth/owner/{job_id}",
                                                 "expires_at": time.time() + APPROVAL_TTL}
                        record["application"]["approval_digest"] = self._application_digest(record)
                    self._save(record)
            finally:
                self.active.pop(job_id, None)
                lease.close()
        return self.public(record)

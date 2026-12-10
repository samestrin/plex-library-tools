"""plex-library-tools setup: register the home view as a session hook for Claude Code, Codex and OpenCode.

Each agent then starts a session in a library folder with the home view in its context (AXI principle 7).
Only files inside the project folder are written, never ~/.claude or ~/.codex. Settings files are merged
(other keys and hooks are kept); a hook setup wrote earlier that names a moved binary is repaired; a second
run changes no bytes. Everything is planned before anything is written, so a file that can't be merged
stops the run with nothing half done. It never prompts.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

try:
    import tomllib  # Python 3.11+: checks each edit of .codex/config.toml
except ImportError:  # pragma: no cover - Python 3.9 and 3.10
    tomllib = None

NAME = "plex-library-tools"
TARGETS = ("claude", "codex", "opencode")
OPENCODE_MARKER = "// Managed by `plex-library-tools setup`"
# The OpenCode plugin: adds the home view to the session's system context once per session (OpenCode 2 through
# setup(ctx), OpenCode 1 through server(input)), and no tool. A failed run adds an error line, not nothing.
OPENCODE_PLUGIN = OPENCODE_MARKER + """; a later run rewrites this file.
// Adds the plex-library-tools home view to OpenCode's system context. No tool.
import { execFile } from "node:child_process";

const command = %s;

function homeView(directory) {
  return new Promise((resolve) => {
    execFile(command[0], command.slice(1), { cwd: directory || process.cwd(), timeout: 10000, env: { ...process.env, PLT_OUTPUT: "axi" } }, (err, stdout, stderr) => {
      if (err) {
        const reason = String(stderr || stdout || err.message).trim() || err.message;
        resolve("error: plex-library-tools home view failed: " + reason);
        return;
      }
      resolve(String(stdout).trim());
    });
  });
}

function contextFor(directory) {
  const sessions = new Map();
  return async (sessionID) => {
    const key = sessionID ?? "";
    if (!sessions.has(key)) sessions.set(key, homeView(directory));
    return sessions.get(key);
  };
}

export default {
  id: "plex-library-tools",
  // OpenCode 2.
  async setup(ctx) {
    const context = contextFor(ctx.location.directory);
    await ctx.session.hook("context", async (event) => {
      const text = await context(event.sessionID);
      if (text) event.system.push({ type: "text", text });
    });
  },
  // OpenCode 1.
  async server({ directory }) {
    const context = contextFor(directory);
    return {
      "experimental.chat.system.transform": async (input, output) => {
        const text = await context(input.sessionID);
        if (text) output.system.push(text);
      },
    };
  },
};
"""
FEATURES_RE = re.compile(r"^\s*\[\s*features\s*\]\s*(#.*)?$")
TABLE_RE = re.compile(r"^\s*\[")
HOOKS_KEY_RE = re.compile(r"""^\s*(?:hooks|"hooks"|'hooks')\s*=""")
HOOKS_BOOL_RE = re.compile(r"""^(\s*(?:hooks|"hooks"|'hooks')\s*=\s*)(?:true|false)(\s*(?:#.*)?)$""")


class SetupError(Exception):
    """A problem that stops setup before anything is written; code is the exit code (1, or 2 for a usage error)."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


Plan = Tuple[str, bytes, bool]  # (path relative to the project, content, changed)


def running_executable() -> str:
    """The path this run was started from: the installed script or the .pyz file."""
    return str(Path(sys.argv[0]).resolve()) if sys.argv and sys.argv[0] else ""


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.realpath(a) == os.path.realpath(b)


def hook_command() -> str:
    """The command the hooks run: the bare name when PATH finds this very tool, else its absolute path (through
    this Python when the file can't be run by itself, as a .pyz without the executable bit)."""
    exe = running_executable()
    if not exe or not os.path.isabs(exe) or not os.path.exists(exe) or os.path.basename(exe) not in (NAME, NAME + ".pyz"):
        raise SetupError(f"setup must run from the installed {NAME} or {NAME}.pyz (this run is {exe or 'unknown'}), so the hook "
                         f"can run it again; install it and run `{NAME} setup`")
    on_path = shutil.which(NAME)
    if on_path and _same_file(on_path, exe):
        return NAME
    if os.access(exe, os.X_OK):
        return shlex.quote(exe)
    return shlex.join([sys.executable, exe])


def is_setup_hook(command: str) -> bool:
    """A hook command setup writes: the bare name, an absolute path to plex-library-tools(.pyz), or a Python
    running such a .pyz. Anything else (the tool with arguments, other tools) belongs to the user."""
    if command == NAME:
        return True
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if len(words) == 1:
        return os.path.isabs(words[0]) and os.path.basename(words[0]) in (NAME, NAME + ".pyz")
    return (len(words) == 2 and os.path.basename(words[0]).startswith("python") and os.path.isabs(words[1])
            and os.path.basename(words[1]) == NAME + ".pyz")  # a Python running the .pyz


def _command_words(hook: str) -> List[str]:
    return [NAME] if hook == NAME else shlex.split(hook)


def project_dir(path: str) -> Path:
    folder = Path(path).expanduser()
    if not folder.is_dir():
        raise SetupError(f"{folder} is not a folder", code=2)
    folder = folder.resolve()
    if folder == Path.home().resolve():
        raise SetupError(f"{folder} is your home folder; setup writes project settings only, never ~/.claude or ~/.codex; run it in a library or project folder")
    return folder


def _inside(project: Path, rel: str) -> Path:
    """The file's path, refused when a symlink on the way sends it outside the project."""
    path = project / rel
    existing = path
    while not os.path.lexists(existing) and existing != existing.parent:
        existing = existing.parent
    resolved = existing.resolve() / path.relative_to(existing)
    if resolved != project and project not in resolved.parents:
        raise SetupError(f"{path} resolves to {resolved}, outside the project; refusing to write through it")
    return path


def _read(project: Path, rel: str) -> Optional[bytes]:
    path = _inside(project, rel)
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as err:
        raise SetupError(f"cannot read {path}: {err.strerror or err}") from None


def _repair(groups: list, hook: str) -> Tuple[list, bool, bool]:
    """(groups, found, changed): exactly one setup hook is left, running `hook`. The first is rewritten when it
    differs, later ones are dropped (and a group they empty), and every other hook stays as it was."""
    out, found, changed = [], False, False
    for group in groups:
        entries = group.get("hooks") if isinstance(group, dict) else None
        if not isinstance(entries, list):
            out.append(group)
            continue
        kept, touched = [], False
        for entry in entries:
            command = entry.get("command") if isinstance(entry, dict) else None
            if not isinstance(command, str) or not is_setup_hook(command):
                kept.append(entry)
            elif found:
                touched = True
            elif command != hook:
                kept.append({**entry, "command": hook})
                found = touched = True
            else:
                kept.append(entry)
                found = True
        if not touched:
            out.append(group)
            continue
        changed = True
        if kept:
            out.append({**group, "hooks": kept})
    return out, found, changed


def _plan_settings(project: Path, rel: str, hook: str) -> Plan:
    raw = _read(project, rel)
    data: Dict = {}
    if raw is not None:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as err:
            raise SetupError(f"{project / rel} is not valid JSON ({err}); refusing to overwrite") from None
        if not isinstance(data, dict):
            raise SetupError(f"{project / rel} is not a JSON object; refusing to overwrite")
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        raise SetupError(f'{project / rel}: "hooks" is not an object; refusing to overwrite')
    groups = hooks.get("SessionStart", [])
    if not isinstance(groups, list):
        raise SetupError(f'{project / rel}: "hooks.SessionStart" is not a list; refusing to overwrite')
    groups, found, changed = _repair(groups, hook)
    if found and not changed:
        return rel, raw or b"", False
    if not found:
        groups.append({"hooks": [{"type": "command", "command": hook}]})
    data["hooks"] = {**hooks, "SessionStart": groups}
    return rel, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), True


def _plan_codex_config(project: Path) -> Plan:
    """config.toml with [features] hooks = true, by editing lines, so comments and order survive."""
    rel = ".codex/config.toml"
    raw = _read(project, rel)
    text = raw.decode("utf-8") if raw is not None else ""
    if tomllib is None and ('"""' in text or "\'\'\'" in text):
        raise SetupError(f"{project / rel} has multi-line strings, which this Python can't check an edit of; add [features] hooks = true by hand")
    lines = text.splitlines(keepends=True)
    header = next((i for i, line in enumerate(lines) if FEATURES_RE.match(line.rstrip("\r\n"))), None)
    if header is not None:
        end = next((j for j in range(header + 1, len(lines)) if TABLE_RE.match(lines[j])), len(lines))
        key = next((j for j in range(header + 1, end) if HOOKS_KEY_RE.match(lines[j])), None)
        if key is not None:
            body = lines[key].rstrip("\r\n")
            match = HOOKS_BOOL_RE.match(body)
            if match and body == match.group(1) + "true" + match.group(2):
                return rel, raw or b"", False
            new = match.group(1) + "true" + match.group(2) if match else "hooks = true"
            lines[key] = new + lines[key][len(body):]
        else:
            if not lines[header].endswith("\n"):
                lines[header] += "\n"
            lines.insert(header + 1, "hooks = true\n")
        out = "".join(lines)
    elif re.search(r"^\s*features\s*[.=]", text, re.MULTILINE):
        raise SetupError(f"{project / rel} sets features outside a [features] table; refusing to overwrite; add hooks = true to it by hand")
    else:
        out = text + ("\n" if text and not text.endswith("\n") else "") + ("\n" if text else "") + "[features]\nhooks = true\n"
    if tomllib is not None:
        try:
            if tomllib.loads(out).get("features", {}).get("hooks") is not True:
                raise ValueError("features.hooks is not true")
        except ValueError as err:
            raise SetupError(f"{project / rel}: cannot add [features] hooks = true ({err}); refusing to overwrite; add it by hand") from None
    return rel, out.encode("utf-8"), True


def _plan_claude(project: Path, hook: str, skill: str) -> List[Plan]:
    rel = ".claude/skills/plex-library-tools/SKILL.md"
    content = skill.encode("utf-8")
    return [_plan_settings(project, ".claude/settings.json", hook), (rel, content, _read(project, rel) != content)]


def _plan_codex(project: Path, hook: str, skill: str) -> List[Plan]:
    return [_plan_settings(project, ".codex/hooks.json", hook), _plan_codex_config(project)]


def _plan_opencode(project: Path, hook: str, skill: str) -> List[Plan]:
    rel = ".opencode/plugins/plex-library-tools.js"
    existing = _read(project, rel)
    if existing is not None and not existing.startswith(OPENCODE_MARKER.encode("utf-8")):
        raise SetupError(f"{project / rel} was not written by setup; refusing to overwrite it; move it aside and run setup again")
    content = (OPENCODE_PLUGIN % json.dumps(_command_words(hook))).encode("utf-8")
    return [(rel, content, existing != content)]


PLANNERS: Dict[str, Callable[[Path, str, str], List[Plan]]] = {"claude": _plan_claude, "codex": _plan_codex, "opencode": _plan_opencode}


def parse_targets(text: str) -> List[str]:
    names = [n.strip() for n in text.split(",") if n.strip()]
    bad = [n for n in names if n not in TARGETS]
    if not names or bad:
        raise ValueError(f"--target: {', '.join(bad) or 'nothing'} is not one of {', '.join(TARGETS)}")
    return [t for t in TARGETS if t in names]


def run_setup(path: str, targets: List[str], dry_run: bool, skill: str) -> dict:
    """Plan every file, then write the ones that change (unless dry_run). The result names each file and what happened."""
    project = project_dir(path)
    hook = hook_command()
    plans = [plan for target in targets for plan in PLANNERS[target](project, hook, skill)]
    files = []
    for rel, content, changed in plans:
        status = "unchanged"
        if changed and dry_run:
            status = "would_write"
        elif changed:
            _write(_inside(project, rel), content)
            status = "wrote"
        files.append({"path": rel, "status": status})
    return {"dir": str(project), "targets": targets, "hook": hook, "dry_run": dry_run,
            "changed": any(changed for _, _, changed in plans), "files": files}


def _write(target: Path, content: bytes) -> None:
    """Write a whole new file next to the old one, then swap it in, so a crash never leaves half a file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_bytes(content)
        os.replace(temp, target)
    except OSError as err:
        temp.unlink(missing_ok=True)
        raise SetupError(f"cannot write {target}: {err.strerror or err}") from None


def human_lines(result: dict) -> List[str]:
    lines = [f"{f['status'].replace('_', ' ')} {f['path']}" for f in result["files"]] + [f"hook: {result['hook']}"]
    if not result["changed"]:
        lines.append(f"nothing to do: plex-library-tools is already set up in {result['dir']}")
    elif result["dry_run"]:
        lines.append(f"dry run: nothing written in {result['dir']}")
    else:
        lines.append(f"set up plex-library-tools in {result['dir']}")
    return lines

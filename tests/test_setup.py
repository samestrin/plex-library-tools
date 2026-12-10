"""plex-library-tools setup: session hooks for Claude Code, Codex and OpenCode, and the skill (AXI principle 7)."""

import json
import os
import sys
from pathlib import Path

import pytest

from plex_library_tools.cli import home, setup


@pytest.fixture
def project(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setenv("PLT_OUTPUT", "axi")
    path = tmp_path_factory.mktemp("project")
    exe = path.parent / "bin" / "plex-library-tools"
    exe.parent.mkdir(exist_ok=True)
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    monkeypatch.setattr(setup, "running_executable", lambda: str(exe))
    monkeypatch.setattr(setup.shutil, "which", lambda name: str(exe))  # on PATH: the bare name is used
    return path


@pytest.fixture
def run(capsys):
    def call(*argv):
        capsys.readouterr()
        try:
            code = home.main(["setup", *[str(a) for a in argv]])
        except SystemExit as err:
            code = err.code
        out, err = capsys.readouterr()
        return code, out, err

    return call


def result(run, *argv):
    code, out, err = run("--json", *argv)
    return code, json.loads(out)


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def session_commands(settings: dict):
    return [h["command"] for group in settings["hooks"]["SessionStart"] for h in group["hooks"]]


def test_claude_gets_a_session_hook_and_the_skill(run, project):
    code, data = result(run, "--path", project)
    assert code == 0 and data["targets"] == ["claude"] and data["hook"] == "plex-library-tools" and data["changed"] is True
    assert {f["path"]: f["status"] for f in data["files"]} == {
        ".claude/settings.json": "wrote", ".claude/skills/plex-library-tools/SKILL.md": "wrote"}
    assert session_commands(read(project / ".claude/settings.json")) == ["plex-library-tools"]
    assert (project / ".claude/skills/plex-library-tools/SKILL.md").read_text(encoding="utf-8") == home.skill_text()


def test_a_second_run_changes_no_bytes(run, project):
    run("--path", project, "--target", "claude,codex,opencode")
    before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
    code, data = result(run, "--path", project, "--target", "claude,codex,opencode")
    assert code == 0 and data["changed"] is False and {f["status"] for f in data["files"]} == {"unchanged"}
    assert {p: p.read_bytes() for p in project.rglob("*") if p.is_file()} == before


def test_other_settings_and_hooks_are_kept(run, project):
    settings = project / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"model": "x", "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "other-tool"}]}],
                                                             "Stop": [{"hooks": [{"type": "command", "command": "bye"}]}]}}))
    run("--path", project)
    data = read(settings)
    assert data["model"] == "x" and data["hooks"]["Stop"][0]["hooks"][0]["command"] == "bye"
    assert session_commands(data) == ["other-tool", "plex-library-tools"]
    assert list(data) == ["model", "hooks"]  # key order is kept


def test_a_moved_binary_is_repaired_in_place(run, project, monkeypatch):
    settings = project / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "/old/place/plex-library-tools"}]},
                                                               {"hooks": [{"type": "command", "command": "plex-library-tools"}]}]}}))
    code, data = result(run, "--path", project)
    assert code == 0 and data["changed"] is True
    assert session_commands(read(settings)) == ["plex-library-tools"]  # the stale one is repaired, the duplicate dropped


def test_without_the_tool_on_path_the_hook_is_its_absolute_path(run, project, monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda name: None)
    code, data = result(run, "--path", project)
    assert code == 0 and data["hook"] == str(project.parent / "bin" / "plex-library-tools")


def test_a_pyz_that_is_not_executable_runs_through_python(run, project, monkeypatch, tmp_path):
    pyz = tmp_path / "plex-library-tools.pyz"
    pyz.write_text("")
    monkeypatch.setattr(setup, "running_executable", lambda: str(pyz))
    monkeypatch.setattr(setup.shutil, "which", lambda name: None)
    code, data = result(run, "--path", project)
    assert data["hook"] == f"{sys.executable} {pyz}"


def test_codex_gets_hooks_and_the_hooks_feature(run, project):
    config = project / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text('model = "m"  # mine\n\n[features]\nhooks = false\nother = 1\n')
    code, data = result(run, "--path", project, "--target", "codex")
    assert code == 0 and {f["path"] for f in data["files"]} == {".codex/hooks.json", ".codex/config.toml"}
    assert session_commands(read(project / ".codex/hooks.json")) == ["plex-library-tools"]
    assert config.read_text() == 'model = "m"  # mine\n\n[features]\nhooks = true\nother = 1\n'


def test_codex_config_without_features_gets_the_table(run, project):
    config = project / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text('model = "m"')
    run("--path", project, "--target", "codex")
    assert config.read_text() == 'model = "m"\n\n[features]\nhooks = true\n'


def test_opencode_gets_a_plugin_and_a_foreign_file_is_refused(run, project):
    code, data = result(run, "--path", project, "--target", "opencode")
    plugin = project / ".opencode/plugins/plex-library-tools.js"
    text = plugin.read_text()
    assert code == 0 and text.startswith(setup.OPENCODE_MARKER) and '["plex-library-tools"]' in text
    plugin.write_text("// mine\n")
    code, out, _ = run("--path", project, "--target", "opencode")
    assert code == 1 and "was not written by setup" in out and plugin.read_text() == "// mine\n"


def test_dry_run_writes_nothing(run, project):
    code, data = result(run, "--path", project, "--target", "claude,codex,opencode", "--dry-run")
    assert code == 0 and data["dry_run"] is True and {f["status"] for f in data["files"]} == {"would_write"}
    assert not any(project.iterdir())


def test_bad_settings_are_refused_and_nothing_is_written(run, project):
    settings = project / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text("{not json")
    code, out, _ = run("--path", project)
    assert code == 1 and "refusing to overwrite" in out and settings.read_text() == "{not json"
    assert not (project / ".claude/skills").exists()


def test_the_home_folder_is_refused(run, project):
    code, out, _ = run("--path", os.environ["HOME"])
    assert code == 1 and "home folder" in out


def test_a_symlink_out_of_the_project_is_refused(run, project, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (project / ".claude").symlink_to(outside, target_is_directory=True)
    code, out, _ = run("--path", project)
    assert code == 1 and "outside the project" in out and not any(outside.iterdir())


@pytest.mark.parametrize("argv", [["--target", "vim"], ["--target", ""], ["--path", "/no/such/folder"]])
def test_bad_values_are_usage_errors(run, project, argv):
    code, out, _ = run(*argv)
    assert code == 2 and out.startswith("error:\n  code: usage")


def test_the_human_output(run, project, monkeypatch):
    monkeypatch.setenv("PLT_OUTPUT", "human")
    code, out, _ = run("--path", project)
    assert code == 0 and "wrote .claude/settings.json" in out and out.rstrip().endswith(f"set up plex-library-tools in {project}")


def test_a_user_hook_that_mentions_the_tool_is_left_alone(run, project):
    settings = project / ".claude/settings.json"
    settings.parent.mkdir()
    mine = [{"hooks": [{"type": "command", "command": "notify /opt/plex-library-tools"}]},
            {"hooks": [{"type": "command", "command": "plex-library-tools --json"}]}]
    settings.write_text(json.dumps({"hooks": {"SessionStart": mine}}))
    run("--path", project)
    assert session_commands(read(settings)) == ["notify /opt/plex-library-tools", "plex-library-tools --json", "plex-library-tools"]


def test_python_running_the_pyz_is_a_setup_hook():
    assert setup.is_setup_hook("/usr/bin/python3 /opt/plex-library-tools.pyz")
    assert setup.is_setup_hook("/opt/bin/plex-library-tools")
    assert not setup.is_setup_hook("notify /opt/plex-library-tools")
    assert not setup.is_setup_hook("/opt/bin/other-tool")


def test_setup_refuses_to_hook_a_file_that_is_not_the_tool(run, project, monkeypatch, tmp_path):
    module = tmp_path / "home.py"
    module.write_text("")
    monkeypatch.setattr(setup, "running_executable", lambda: str(module))
    monkeypatch.setattr(setup.shutil, "which", lambda name: None)
    code, out, _ = run("--path", project)
    assert code == 1 and "plex-library-tools" in out and not (project / ".claude").exists()


def test_codex_features_without_hooks_gets_the_key(run, project):
    config = project / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text("[features]\nother = 1\n\n[x]\ny = 2\n")
    run("--path", project, "--target", "codex")
    assert config.read_text() == "[features]\nhooks = true\nother = 1\n\n[x]\ny = 2\n"


def test_codex_quoted_hooks_key_is_edited_not_doubled(run, project):
    config = project / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text('[features]\n"hooks" = false\n')
    run("--path", project, "--target", "codex")
    assert config.read_text() == '[features]\n"hooks" = true\n'


def test_codex_features_outside_a_table_is_refused(run, project):
    config = project / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text("features.hooks = false\n")
    code, out, _ = run("--path", project, "--target", "codex")
    assert code == 1 and "add hooks = true to it by hand" in out and config.read_text() == "features.hooks = false\n"


def test_codex_multi_line_strings_are_left_to_a_person_without_a_toml_parser(run, project, monkeypatch):
    monkeypatch.setattr(setup, "tomllib", None)
    config = project / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text('x = """\n[features]\n"""\n')
    code, out, _ = run("--path", project, "--target", "codex")
    assert code == 1 and "by hand" in out


def test_a_failed_write_leaves_the_old_file_whole(run, project, monkeypatch):
    settings = project / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text('{"model": "x"}')

    def broken(src, dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(setup.os, "replace", broken)
    code, out, _ = run("--path", project)
    assert code == 1 and "No space left" in out
    assert settings.read_text() == '{"model": "x"}' and not list(settings.parent.glob("*.tmp*"))

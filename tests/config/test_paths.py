from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config.paths import (
    load_env_file_into_environment,
    resolve_config_path,
    resolve_env_file_path,
)


class TestResolveConfigPath:
    def test_explicit_cli_path_wins(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        cli_file = tmp_path / "config.toml"
        cli_file.write_text("[app]\ntitle = 'CLI'\n")
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        result = resolve_config_path(cli_path=cli_file)
        assert result.selected is not None
        assert result.selected.path == cli_file
        assert result.selected.source == "cli"

    def test_env_var_used(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        env_config = tmp_path / "env_config.toml"
        env_config.write_text("[app]\ntitle = 'ENV'\n")
        monkeypatch.setenv("DEVLOG_CONFIG", str(env_config))
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        monkeypatch.setenv("DEVLOG_CONFIG", str(env_config))
        result = resolve_config_path()
        assert result.selected is not None
        assert result.selected.source == "env_var"

    def test_devlog_config_file_alias_is_used(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        alias_config = tmp_path / "alias.toml"
        alias_config.write_text("[app]\ntitle = 'ALIAS'\n")
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        monkeypatch.setenv("DEVLOG_CONFIG_FILE", str(alias_config))

        result = resolve_config_path()

        assert result.selected is not None
        assert result.selected.path == alias_config
        assert result.selected.source == "env_var_alias"

    def test_canonical_config_env_wins_over_alias(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        canonical = tmp_path / "canonical.toml"
        alias = tmp_path / "alias.toml"
        canonical.write_text("[app]\ntitle = 'CANONICAL'\n")
        alias.write_text("[app]\ntitle = 'ALIAS'\n")
        monkeypatch.setenv("DEVLOG_CONFIG", str(canonical))
        monkeypatch.setenv("DEVLOG_CONFIG_FILE", str(alias))

        result = resolve_config_path()

        assert result.selected is not None
        assert result.selected.path == canonical
        assert result.selected.source == "env_var"

    def test_nonexistent_candidates_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        monkeypatch.chdir(tmp_path)
        nonexistent = tmp_path / "nonexistent.toml"
        result = resolve_config_path(cli_path=nonexistent)
        assert result.selected is None
        assert result.reason.startswith("No valid config file")

    def test_cwd_fallback(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        monkeypatch.chdir(tmp_path)
        config_file = tmp_path / "config.toml"
        config_file.write_text("[app]\ntitle = 'CWD'\n")
        result = resolve_config_path()
        assert result.selected is not None
        assert result.selected.source == "cwd"

    def test_symlink_handled(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        real_file = tmp_path / "real.toml"
        real_file.write_text("[app]\ntitle = 'Symlink'\n")
        link = tmp_path / "link.toml"
        link.symlink_to(real_file)
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        result = resolve_config_path(cli_path=link)
        assert result.selected is not None
        assert result.selected.is_symlink is True
        assert result.selected.exists is True

    def test_unreadable_file_skipped(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        monkeypatch.chdir(tmp_path)
        unreadable = tmp_path / "unreadable.toml"
        unreadable.write_text("[app]\ntitle = 'Bad'\n")
        os.chmod(unreadable, 0o000)
        result = resolve_config_path(cli_path=unreadable)
        assert result.selected is None
        os.chmod(unreadable, 0o644)

    def test_candidates_list_populated(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEVLOG_CONFIG", raising=False)
        result = resolve_config_path()
        assert len(result.candidates) > 0
        sources = [c.source for c in result.candidates]
        assert "cwd" in sources


class TestResolveEnvFilePath:
    def test_explicit_cli_path_wins(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        env_file = tmp_path / ".env"
        env_file.write_text("KEY=val\n")
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        result = resolve_env_file_path(cli_path=env_file)
        assert result.selected is not None
        assert result.selected.source == "cli"

    def test_env_var_used(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        env_file = tmp_path / "custom.env"
        env_file.write_text("KEY=val\n")
        monkeypatch.setenv("DEVLOG_ENV_FILE", str(env_file))
        result = resolve_env_file_path()
        assert result.selected is not None
        assert result.selected.source == "env_var"

    def test_cwd_fallback(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        monkeypatch.chdir(tmp_path)
        env_file = tmp_path / ".env"
        env_file.write_text("KEY=val\n")
        result = resolve_env_file_path()
        assert result.selected is not None
        assert result.selected.source == "cwd"

    def test_no_env_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        monkeypatch.chdir(tmp_path)
        result = resolve_env_file_path()
        assert result.selected is None

    def test_system_scope_candidate_is_the_etc_env_file(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        result = resolve_env_file_path(system_mode=True)
        system = [c for c in result.candidates if c.source == "system"]
        assert [c.path for c in system] == [Path("/etc/devlog/.env")]

    def test_user_scope_candidates_use_the_dot_env_spelling(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        result = resolve_env_file_path()
        candidates = {c.source: c.path for c in result.candidates}
        assert candidates["xdg"] == tmp_path / "xdg" / "devlog" / ".env"
        assert candidates["home"] == tmp_path / "home" / ".config" / "devlog" / ".env"

    def test_candidates_list_has_expected_sources(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        result = resolve_env_file_path()
        sources = [c.source for c in result.candidates]
        assert "cwd" in sources


class TestPathCandidate:
    def test_nonexistent_file_properties(self, tmp_path: Path) -> None:
        p = tmp_path / "nope.txt"
        from app.config.paths import _make_candidate

        c = _make_candidate(p, "test")
        assert c.exists is False
        assert c.is_file is False
        assert c.is_symlink is False
        assert c.readable is False
        assert c.writable is False

    def test_existing_file_properties(self, tmp_path: Path) -> None:
        f = tmp_path / "exists.txt"
        f.write_text("hi")
        from app.config.paths import _make_candidate

        c = _make_candidate(f, "test")
        assert c.exists is True
        assert c.is_file is True
        assert c.readable is True
        assert c.writable is True


class TestLoadEnvFileIntoEnvironment:
    def test_loads_the_file_the_resolver_selects(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        env_file = tmp_path / "custom.env"
        env_file.write_text("DEVOLG_TEST_LOADED=from-file\n")
        monkeypatch.setenv("DEVLOG_ENV_FILE", str(env_file))
        monkeypatch.delenv("DEVOLG_TEST_LOADED", raising=False)

        loaded = load_env_file_into_environment()

        assert loaded == env_file
        assert os.environ["DEVOLG_TEST_LOADED"] == "from-file"

    def test_an_exported_variable_wins_over_the_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        env_file = tmp_path / "custom.env"
        env_file.write_text("DEVOLG_TEST_EXPORTED=from-file\n")
        monkeypatch.setenv("DEVLOG_ENV_FILE", str(env_file))
        monkeypatch.setenv("DEVOLG_TEST_EXPORTED", "from-environment")

        load_env_file_into_environment()

        assert os.environ["DEVOLG_TEST_EXPORTED"] == "from-environment"

    def test_returns_none_when_no_env_file_resolves(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        monkeypatch.chdir(tmp_path)

        assert load_env_file_into_environment() is None

    def test_the_working_directory_file_is_the_last_candidate(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEVLOG_ENV_FILE", raising=False)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        (tmp_path / ".env").write_text("DEVOLG_TEST_CWD=from-cwd\n")
        monkeypatch.delenv("DEVOLG_TEST_CWD", raising=False)
        monkeypatch.chdir(tmp_path)

        loaded = load_env_file_into_environment()

        assert loaded is not None
        assert loaded == Path(".env")
        assert os.environ["DEVOLG_TEST_CWD"] == "from-cwd"

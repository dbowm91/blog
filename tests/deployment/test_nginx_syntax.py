from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NGINX_CONF = ROOT / "nginx/nginx.conf"
BLOG_CONF = ROOT / "nginx/conf.d/blog.conf"

NGINX = shutil.which("nginx")
OPENSSL = shutil.which("openssl")


def _location_regexes(config: str) -> list[tuple[int, str, str]]:
    found: list[tuple[int, str, str]] = []
    for line_no, line in enumerate(config.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith("location ~"):
            continue
        regex = stripped[len("location ~") :].strip()
        if regex.endswith("{"):
            regex = regex[:-1].strip()
        found.append((line_no, stripped, regex))
    return found


def _run_nginx_syntax_check(tmp_path: Path, blog_conf: str) -> subprocess.CompletedProcess[str]:
    certs = tmp_path / "certs"
    certs.mkdir(exist_ok=True)
    subprocess.run(
        [
            OPENSSL,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(certs / "privkey.pem"),
            "-out",
            str(certs / "fullchain.pem"),
            "-days",
            "1",
            "-subj",
            "/CN=blog.local",
        ],
        check=True,
        capture_output=True,
    )

    conf_d = tmp_path / "conf.d"
    conf_d.mkdir(exist_ok=True)
    rewritten = blog_conf.replace("/etc/nginx/certs/", f"{certs}/")
    rewritten = rewritten.replace("http://blog:5000", "http://127.0.0.1:5000")
    (conf_d / "blog.conf").write_text(rewritten, encoding="utf-8")

    nginx_conf = NGINX_CONF.read_text(encoding="utf-8")
    nginx_conf = nginx_conf.replace("user nginx;", "")
    nginx_conf = nginx_conf.replace(
        "error_log /var/log/nginx/error.log warn;", f"error_log {tmp_path}/error.log warn;"
    )
    nginx_conf = nginx_conf.replace("pid /var/run/nginx.pid;", f"pid {tmp_path}/nginx.pid;")
    nginx_conf = nginx_conf.replace("include /etc/nginx/mime.types;", "")
    nginx_conf = nginx_conf.replace(
        "access_log /var/log/nginx/access.log main;", f"access_log {tmp_path}/access.log main;"
    )
    nginx_conf = nginx_conf.replace(
        "include /etc/nginx/conf.d/*.conf;", f"include {conf_d}/*.conf;"
    )
    assert f"include {conf_d}/*.conf;" in nginx_conf
    nginx_conf_path = tmp_path / "nginx.conf"
    nginx_conf_path.write_text(nginx_conf, encoding="utf-8")

    return subprocess.run(
        [NGINX, "-t", "-c", str(nginx_conf_path)],
        capture_output=True,
        text=True,
    )


def test_every_location_regex_is_quoted() -> None:
    """nginx reads an unquoted regex that holds a brace as two tokens."""
    config = BLOG_CONF.read_text(encoding="utf-8")
    for line_no, stripped, regex in _location_regexes(config):
        assert regex.startswith('"') and regex.endswith('"'), (
            f"line {line_no} is not quoted: {stripped}"
        )


@pytest.mark.skipif(NGINX is None, reason="nginx is not installed")
@pytest.mark.skipif(OPENSSL is None, reason="openssl is not installed")
def test_the_shipped_configuration_passes_the_nginx_syntax_check(tmp_path: Path) -> None:
    """The compose service mounts these two files into the nginx container."""
    result = _run_nginx_syntax_check(tmp_path, BLOG_CONF.read_text(encoding="utf-8"))

    assert result.returncode == 0, result.stderr
    assert "[emerg]" not in result.stderr, result.stderr


@pytest.mark.skipif(NGINX is None, reason="nginx is not installed")
@pytest.mark.skipif(OPENSSL is None, reason="openssl is not installed")
def test_the_syntax_check_rejects_an_unquoted_location_regex(tmp_path: Path) -> None:
    """The check has to be able to fail, or it proves nothing."""
    quoted = BLOG_CONF.read_text(encoding="utf-8")
    unquoted = quoted.replace('location ~ "', "location ~ ").replace('$" {', "$ {")
    assert unquoted != quoted

    result = _run_nginx_syntax_check(tmp_path, unquoted)

    assert result.returncode != 0
    assert "[emerg]" in result.stderr

#!/usr/bin/env bash
set -euo pipefail

# Deploy this checkout onto a server.
#
# Docker (canonical):
#   scripts/deploy.sh --docker --domain blog.example.com
#
# Native (venv + systemd, for small hosts without Docker):
#   scripts/deploy.sh --native --domain blog.example.com
#
# The script never prints secret values and never overwrites an existing
# secret. It reuses the repository's own deployment renderers for systemd
# units and Caddy configuration.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

MODE="docker"
DOMAIN=""
PREFIX="/opt/devlog"
SERVICE_USER="devlog"
ADMIN_USERNAME="admin"
ADMIN_EMAIL=""
NO_TLS=false
DRY_RUN=false
SKIP_BUILD=false
APP_PORT=5000
CAPTCHA=false

log()  { printf '%s\n' "$*"; }
info() { printf '\033[34m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[32m  ok\033[0m %s\n' "$*"; }
warn() { printf '\033[33m  warn\033[0m %s\n' "$*"; }
die()  { printf '\033[31m  fail\033[0m %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Deploy this checkout onto a server.

Usage:
  scripts/deploy.sh [OPTIONS]

Modes:
  --docker            Docker Compose deployment (default)
  --native            Native deployment: virtualenv + systemd units

Options:
  --domain NAME       Public domain. Enables Caddy with automatic TLS.
  --no-tls            Do not start a TLS proxy
  --prefix PATH       Native install prefix (default: /opt/devlog)
  --service-user NAME Native service account (default: devlog)
  --admin-username NAME  Admin account name (default: admin)
  --admin-email ADDRESS  Admin recovery address
  --captcha           Require a proof of work before a comment is accepted
  --skip-build        Reuse existing images instead of rebuilding
  --dry-run           Print the plan without changing anything
  --help              Show this help

Examples:
  scripts/deploy.sh --docker --domain blog.example.com
  scripts/deploy.sh --docker --domain blog.example.com --captcha
  scripts/deploy.sh --native --domain blog.example.com --prefix /opt/devlog
EOF
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "$2"
}

require_cmd_or_plan() {
  local command_name="$1"
  local message="$2"
  if command -v "$command_name" >/dev/null 2>&1; then
    return 0
  fi
  if [ "$DRY_RUN" = true ]; then
    warn "$message A dry run continues without it."
    return 0
  fi
  die "$message"
}

parse_args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --docker) MODE="docker"; shift ;;
      --native) MODE="native"; shift ;;
      --domain) [ $# -ge 2 ] || die "--domain requires a value"; DOMAIN="$2"; shift 2 ;;
      --prefix) [ $# -ge 2 ] || die "--prefix requires a value"; PREFIX="$2"; shift 2 ;;
      --service-user) [ $# -ge 2 ] || die "--service-user requires a value"; SERVICE_USER="$2"; shift 2 ;;
      --admin-username) [ $# -ge 2 ] || die "--admin-username requires a value"; ADMIN_USERNAME="$2"; shift 2 ;;
      --admin-email) [ $# -ge 2 ] || die "--admin-email requires a value"; ADMIN_EMAIL="$2"; shift 2 ;;
      --captcha) CAPTCHA=true; shift ;;
      --no-tls) NO_TLS=true; shift ;;
      --skip-build) SKIP_BUILD=true; shift ;;
      --dry-run) DRY_RUN=true; shift ;;
      --help|-h) usage; exit 0 ;;
      *) die "Unknown option: $1 (use --help)" ;;
    esac
  done
  if [ -n "$DOMAIN" ] && [ "$NO_TLS" = true ]; then
    die "--domain and --no-tls cannot be combined"
  fi
}

python_bin() {
  if command -v python3 >/dev/null 2>&1; then
    printf 'python3'
  else
    printf ''
  fi
}

random_secret() {
  python3 -c 'import secrets; print(secrets.token_hex(32))'
}

random_password() {
  python3 -c 'import secrets; print(secrets.token_urlsafe(18))'
}

run_privileged() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  elif command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
    sudo "$@"
  else
    die "This step needs root. Run as root or install passwordless sudo."
  fi
}

port_is_free() {
  python3 - "$1" <<'PY'
import socket, sys
port = int(sys.argv[1])
sock = socket.socket()
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    sock.bind(("0.0.0.0", port))
except OSError:
    sys.exit(1)
finally:
    sock.close()
PY
}

wait_for_health() {
  local url="$1"
  local attempts="${2:-60}"
  local i=0
  while [ "$i" -lt "$attempts" ]; do
    if curl -fsS --max-time 3 "$url" >/dev/null 2>&1; then
      return 0
    fi
    i=$((i + 1))
    sleep 2
  done
  return 1
}

env_value() {
  local file="$1"
  local key="$2"
  [ -f "$file" ] || return 0
  grep -E "^${key}=" "$file" 2>/dev/null | tail -1 | cut -d= -f2- || true
}

set_env_value() {
  local file="$1"
  local key="$2"
  local value="$3"
  local tmp
  tmp="$(mktemp "${file}.XXXXXX")"
  if [ -f "$file" ]; then
    grep -v -E "^${key}=" "$file" > "$tmp" || true
  fi
  printf '%s=%s\n' "$key" "$value" >> "$tmp"
  cat "$tmp" > "$file"
  rm -f "$tmp"
}

docker_prefix() {
  if docker info >/dev/null 2>&1; then
    printf ''
    return 0
  fi
  if command -v sudo >/dev/null 2>&1 && sudo -n docker info >/dev/null 2>&1; then
    printf 'sudo '
    return 0
  fi
  die "The Docker daemon is not reachable as $(id -un). Add this account to the docker group, or run the script with sudo."
}

compose() {
  local subcommand="$1"
  shift
  # shellcheck disable=SC2086
  if docker compose version >/dev/null 2>&1; then
    $DOCKER_CMD docker compose "$subcommand" "$@"
  else
    $DOCKER_CMD docker-compose "$subcommand" "$@"
  fi
}

ensure_docker_env() {
  local env_file="$REPO_ROOT/.env"
  if [ ! -f "$env_file" ]; then
    if [ "$DRY_RUN" = true ]; then
      info "[dry-run] Would create .env from .env.example with generated secrets"
      return 0
    fi
    if [ -f "$REPO_ROOT/.env.example" ]; then
      cp "$REPO_ROOT/.env.example" "$env_file"
    else
      : > "$env_file"
    fi
    chmod 600 "$env_file"
    ok "Created .env from the example file"
  fi

  if [ "$DRY_RUN" = true ]; then
    info "[dry-run] Would set SECRET_KEY, ADMIN_PASSWORD, COMMENT_CAPTCHA_SECRET, BASE_URL and COMPOSE_PROFILES in .env"
    if [ "$CAPTCHA" = true ]; then
      info "[dry-run] Would require a proof of work before every comment is accepted"
    fi
    return 0
  fi

  if [ -z "$(env_value "$env_file" SECRET_KEY)" ]; then
    set_env_value "$env_file" "SECRET_KEY" "$(random_secret)"
    ok "Generated SECRET_KEY"
  fi
  if [ -z "$(env_value "$env_file" ADMIN_PASSWORD)" ]; then
    set_env_value "$env_file" "ADMIN_PASSWORD" "$(random_password)"
    ok "Generated ADMIN_PASSWORD"
  fi
  if [ -z "$(env_value "$env_file" COMMENT_CAPTCHA_SECRET)" ]; then
    set_env_value "$env_file" "COMMENT_CAPTCHA_SECRET" "$(random_secret)"
    ok "Generated COMMENT_CAPTCHA_SECRET"
  fi
  set_env_value "$env_file" "ADMIN_USERNAME" "$ADMIN_USERNAME"

  enable_captcha "$env_file"

  local base_url=""
  if [ -n "$DOMAIN" ]; then
    base_url="https://${DOMAIN}"
  fi
  set_env_value "$env_file" "BASE_URL" "$base_url"

  local profiles="production"
  if [ -n "$DOMAIN" ] && [ "$NO_TLS" = false ]; then
    profiles="production,reverse-proxy"
    set_env_value "$env_file" "CADDY_DOMAIN" "$DOMAIN"
  fi
  set_env_value "$env_file" "COMPOSE_PROFILES" "$profiles"
  ok "Prepared .env (profiles: ${profiles})"
}

enable_captcha() {
  local env_file="$1"
  if [ "$CAPTCHA" != true ]; then
    return 0
  fi
  if [ "$DRY_RUN" = true ]; then
    info "[dry-run] Would require a proof of work before every comment is accepted"
    return 0
  fi
  if [ ! -f "$env_file" ]; then
    die "The environment file ${env_file} is missing, so the comment captcha cannot be enabled."
  fi
  set_env_value "$env_file" "COMMENT_CAPTCHA_PROVIDER" "altcha"
  ok "Enabled the ALTCHA comment captcha in ${env_file}"
}

enable_native_captcha() {
  local env_file="/etc/devlog/.env"
  if [ "$CAPTCHA" != true ]; then
    return 0
  fi
  if [ "$DRY_RUN" = true ]; then
    info "[dry-run] Would require a proof of work before every comment is accepted"
    return 0
  fi
  if [ ! -f "$env_file" ]; then
    die "The environment file ${env_file} is missing, so the comment captcha cannot be enabled."
  fi
  run_privileged python3 - "$env_file" <<'PY'
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as handle:
    lines = handle.read().splitlines()
kept = [line for line in lines if not line.startswith("COMMENT_CAPTCHA_PROVIDER=")]
kept.append("COMMENT_CAPTCHA_PROVIDER=altcha")
with open(path, "w", encoding="utf-8") as handle:
    handle.write("\n".join(kept) + "\n")
PY
  ok "Enabled the ALTCHA comment captcha in ${env_file}"
}

check_ports() {
  local tls_ports=""
  if [ -n "$DOMAIN" ] && [ "$NO_TLS" = false ]; then
    tls_ports="80 443"
  fi
  local port
  for port in $APP_PORT $tls_ports; do
    if port_is_free "$port"; then
      ok "Port ${port} is free"
    else
      die "Port ${port} is already in use. Stop the service that owns it, or deploy without TLS (--no-tls)."
    fi
  done
}

docker_deploy() {
  require_cmd_or_plan docker "Docker is required for the Docker deployment path."
  require_cmd_or_plan python3 "python3 is required to generate secrets."
  if [ "$DRY_RUN" = true ]; then
    warn "Docker and Compose were not probed in dry-run mode."
  else
    if ! docker compose version >/dev/null 2>&1 && ! command -v docker-compose >/dev/null 2>&1; then
      die "Docker Compose is required. Install the compose plugin or the docker-compose binary."
    fi
    DOCKER_CMD="$(docker_prefix)"
    ok "Docker is reachable"
  fi

  ensure_docker_env

  if [ "$DRY_RUN" = true ]; then
    info "[dry-run] Would run: docker compose up -d$([ "$SKIP_BUILD" = true ] || printf ' --build')"
    info "[dry-run] Would wait for http://127.0.0.1:${APP_PORT}/health"
    return 0
  fi

  check_ports

  info "Starting the stack..."
  if [ "$SKIP_BUILD" = true ]; then
    compose up -d
  else
    compose up -d --build
  fi
  ok "Stack started"

  if ! wait_for_health "http://127.0.0.1:${APP_PORT}/health" 60; then
    warn "The health endpoint did not answer in time. Recent logs:"
    compose logs --tail=30 blog || true
    die "Deployment did not become healthy"
  fi
  ok "Health check passed"

  print_summary docker
}

print_summary() {
  local mode="$1"
  local public_url="http://127.0.0.1:${APP_PORT}"
  if [ -n "$DOMAIN" ]; then
    public_url="https://${DOMAIN}"
  fi
  log ""
  log "DevLog is running."
  log "  Public URL:  ${public_url}"
  log "  Local URL:   http://127.0.0.1:${APP_PORT}"
  log "  Admin panel: ${public_url}/admin/login"
  if [ "$mode" = "docker" ]; then
    log "  Credentials: ${REPO_ROOT}/.env (ADMIN_USERNAME, ADMIN_PASSWORD)"
  else
    log "  Credentials: /etc/devlog/.env (ADMIN_USERNAME, ADMIN_PASSWORD)"
  fi
  if [ "$CAPTCHA" = true ]; then
    log "  Comment captcha: a proof of work is required before a comment is accepted"
  fi
  log ""
  log "Next steps:"
  if [ "$mode" = "docker" ]; then
    log "  docker compose logs -f blog"
    log "  docker compose restart"
    log "  docker compose down"
  else
    log "  systemctl status devlog-web"
    log "  journalctl -u devlog-web -f"
    log "  systemctl restart devlog-web"
  fi
}

repo_version() {
  python3 - <<'PY'
import re, pathlib
text = pathlib.Path("pyproject.toml").read_text()
match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
print(match.group(1) if match else "source")
PY
}

install_launcher() {
  local launcher="/usr/local/bin/devlog"
  local tmp
  tmp="$(mktemp)"
  printf '#!/bin/sh\nexec %s/current/venv/bin/devlog "$@"\n' "$PREFIX" > "$tmp"
  chmod 755 "$tmp"
  run_privileged cp "$tmp" "$launcher"
  rm -f "$tmp"
  ok "Installed the devlog launcher at ${launcher}"
}

ensure_service_account() {
  if id -u "$SERVICE_USER" >/dev/null 2>&1; then
    ok "Service account ${SERVICE_USER} exists"
    return 0
  fi
  run_privileged useradd --system --home-dir /var/lib/devlog --shell /usr/sbin/nologin "$SERVICE_USER"
  ok "Created service account ${SERVICE_USER}"
}

run_onboarding() {
  if [ -f /etc/devlog/config.toml ] && [ -f /etc/devlog/.env ]; then
    ok "Existing configuration in /etc/devlog kept"
    return 0
  fi
  local password_file
  password_file="$(mktemp)"
  chmod 600 "$password_file"
  printf '%s\n' "$(random_password)" > "$password_file"

  local site_option=()
  if [ -n "$DOMAIN" ]; then
    site_option=(--site-url "https://${DOMAIN}")
  fi
  local email_option=()
  if [ -n "$ADMIN_EMAIL" ]; then
    email_option=(--admin-email "$ADMIN_EMAIL")
  fi

  run_privileged env \
    DEVLOG_CONFIG_FILE=/etc/devlog/config.toml \
    DEVLOG_ENV_FILE=/etc/devlog/.env \
    "$PREFIX/current/venv/bin/devlog" onboard run \
    --mode native --scope system --profile native-production --non-interactive \
    --admin-username "$ADMIN_USERNAME" \
    --admin-password-file "$password_file" \
    "${site_option[@]}" "${email_option[@]}"
  rm -f "$password_file"
  ok "Wrote /etc/devlog/config.toml and /etc/devlog/.env"
}

install_units() {
  run_privileged env \
    DEVLOG_CONFIG_FILE=/etc/devlog/config.toml \
    DEVLOG_ENV_FILE=/etc/devlog/.env \
    "$PREFIX/current/venv/bin/devlog" deploy install --mode system --target systemd --force
  run_privileged chown -R "${SERVICE_USER}:${SERVICE_USER}" /var/lib/devlog /var/log/devlog
  for managed_file in /etc/devlog/config.toml /etc/devlog/.env; do
    if [ -f "$managed_file" ]; then
      run_privileged chown "root:${SERVICE_USER}" "$managed_file"
      run_privileged chmod 640 "$managed_file"
    fi
  done
  run_privileged systemctl daemon-reload
  ok "Installed systemd units"
}

install_caddy() {
  if [ -z "$DOMAIN" ] || [ "$NO_TLS" = true ]; then
    return 0
  fi
  run_privileged env \
    DEVLOG_CONFIG_FILE=/etc/devlog/config.toml \
    DEVLOG_ENV_FILE=/etc/devlog/.env \
    "$PREFIX/current/venv/bin/devlog" deploy install --mode system --target caddy --force
  ok "Wrote /etc/caddy/Caddyfile"
  if command -v caddy >/dev/null 2>&1; then
    if run_privileged systemctl reload caddy >/dev/null 2>&1; then
      ok "Reloaded Caddy"
    elif run_privileged systemctl restart caddy >/dev/null 2>&1; then
      ok "Restarted Caddy"
    else
      warn "Caddy is installed but not running. Start it with: systemctl start caddy"
    fi
  else
    warn "Caddy is not installed on this host. Install it (apt install caddy) and it will serve /etc/caddy/Caddyfile."
  fi
}

native_deploy() {
  require_cmd_or_plan python3 "python3 is required for the native deployment path."
  require_cmd_or_plan curl "curl is required for the health check."

  local py_version
  py_version="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  if [ "$py_version" = "3.11" ] || [ "$py_version" = "3.10" ] || [ "$py_version" = "3.9" ] || [ "$py_version" = "3.8" ] || [ "$py_version" = "3.7" ]; then
    die "Python 3.12 or newer is required. Found ${py_version}."
  fi
  python3 -c "import venv" 2>/dev/null || die "The python3 venv module is required but missing."
  ok "Python ${py_version} with venv"

  local version
  version="$(repo_version)"
  local release_dir="${PREFIX}/releases/${version}"
  local venv_dir="${release_dir}/venv"

  if [ "$DRY_RUN" = true ]; then
    info "[dry-run] Would install this checkout into ${venv_dir}"
    info "[dry-run] Would point ${PREFIX}/current at ${release_dir}"
    info "[dry-run] Would onboard the administrator and install systemd units"
    if [ "$CAPTCHA" = true ]; then
      info "[dry-run] Would require a proof of work before every comment is accepted"
    fi
    info "[dry-run] Would enable and start devlog-web.service"
    return 0
  fi

  info "Installing the release into ${release_dir}..."
  run_privileged rm -rf "$venv_dir"
  run_privileged python3 -m venv "$venv_dir"
  run_privileged "$venv_dir/bin/pip" install --quiet --no-cache-dir "$REPO_ROOT"
  run_privileged ln -sfn "$release_dir" "${PREFIX}/current"
  ok "Release installed"

  install_launcher
  ensure_service_account
  run_privileged mkdir -p /var/lib/devlog /var/log/devlog /etc/devlog
  run_onboarding
  enable_native_captcha
  install_units

  info "Starting devlog-web.service..."
  run_privileged systemctl enable --now devlog-web.service

  local port="$APP_PORT"
  if [ -f /etc/systemd/system/devlog-web.service ]; then
    port="$(grep -oE '\-\-port [0-9]+' /etc/systemd/system/devlog-web.service | head -1 | cut -d' ' -f2)"
    port="${port:-$APP_PORT}"
  fi
  if ! wait_for_health "http://127.0.0.1:${port}/health" 60; then
    warn "The health endpoint did not answer in time. Recent logs:"
    run_privileged journalctl -u devlog-web -n 30 --no-pager || true
    die "Deployment did not become healthy"
  fi
  ok "Health check passed"

  install_caddy
  print_summary native
}

main() {
  parse_args "$@"
  case "$MODE" in
    docker) docker_deploy ;;
    native) native_deploy ;;
    *) die "Unknown mode: ${MODE}" ;;
  esac
}

main "$@"

"""Curated, README-checked copy for the project directory."""

PROSE = {
"codegg": {
"summary": "An AI coding agent for terminal workflows, with persistent sessions, a permission gate for its tools, and multiple LLM providers.",
"detail": "CodeGG is a Rust agent for the terminal: start it in your working directory, choose a model, and let it read, edit, and run things. Sessions persist, so you can return to the same conversation later. It can change files, run processes, use Git, and call configured services; the README is clear that approval and sandbox settings are the security boundary, including a full-host mode. The doctor command reports what is wired up, and exec runs a one-shot prompt with JSON input and output. Provider-backed runs still need matching credentials and network access. One automation caveat: doctor can report problems and still exit successfully, so do not use its exit code alone as a pass/fail gate. It is version 0.1.0, under active development, and has no published release yet.",
"features": ["Interactive TUI with persistent, resumable sessions", "Model selection across configured providers", "Permission-gated file, shell, and Git tools", "Doctor and validate commands for setup checks", "One-shot exec with JSON input and output"],
"install": "cargo install --locked --path .", "tech": ["Rust", "Terminal UI", "JSONC", "MCP servers"],
"why": "Removed the unsupported claim that the sandbox helper guarantees a contained environment; the README identifies permission configuration as the security boundary."
},
"eggsearch": {
"summary": "An MCP search and fetch server for agents. Web search, bounded fetching, and evidence bundles; the default install needs no API key.",
"detail": "eggsearch is a Rust server for live search, bounded fetch, and evidence collection. It merges provider results with reciprocal rank fusion, fetches one URL per call, and can make a deterministic evidence bundle for inspection. The default install is keyless across web, advisory, registry, and scholarly paths; credentialed providers are opt-in. Fetched pages are untrusted data, output sanitization is on by default, and there is no autonomous crawling. It runs as a stdio child process or a Streamable HTTP endpoint bound to loopback.",
"features": ["Keyless search across web, advisories, registries, and papers", "Reciprocal rank fusion for provider results", "One URL per fetch; no autonomous crawling", "Deterministic evidence bundles", "Repository search, fetch, and bounded mapping", "Stdio or loopback-only Streamable HTTP"],
"install": "cargo install eggsearch --locked", "tech": ["Rust", "MCP", "RRF", "PyPI"],
"why": "Kept the claims to fusion and deterministic evidence packaging; the README does not promise reproducible result ordering or verified answers."
},
"eggsact": {
"summary": "A deterministic MCP server and Rust library of 86 tools across maths, text, JSON, regex, paths, shell, config, patching, encoding, and time.",
"detail": "eggsact is a toolbox for coding agents: 86 tools across 23 categories, available over MCP or as an in-process Rust library. The tool cores have no network, clock, or filesystem state. There is a full catalogue and a lower-context discovery surface, plus integration snippets for several editors and coding agents. It is a Rust reimplementation of Python eggcalc; the README tracks 37 behavioural differences rather than claiming the two are identical.",
"features": ["86 tools across 23 categories", "Natural-language calculator and unit conversion", "Full catalogue or lower-context discovery", "MCP over stdio or an in-process Rust library", "Integration snippets for Zed, Codex, Claude, Cursor, VS Code, and OpenCode"],
"install": "cargo install eggsact", "tech": ["Rust", "MCP", "JSON-RPC"],
"why": "Removed the universal cross-machine output guarantee; the README scopes determinism to tool cores without network, clock, or filesystem state."
},
"eggpool": {
"summary": "A proxy that puts AI provider accounts behind OpenAI- and Anthropic-compatible endpoints, so local clients can use different accounts through one service.",
"detail": "eggpool serves OpenAI Chat Completions, OpenAI Responses, and Anthropic Messages-compatible endpoints, with protocol translation where needed. It routes across accounts using load, discovered models, quota, and health, and records request, token, latency, error, and cost data in SQLite. It is designed for small deployments, including a Raspberry Pi. Read the bind setting before deploying: the default is 0.0.0.0:11300, not loopback, so use firewall controls; do not expose browser sign-in over plain HTTP.",
"features": ["OpenAI Chat Completions, Responses, and Anthropic Messages", "Routing by load, quota, and health", "SQLite metrics and dashboard", "Managed users, tokens, budgets, and model policies", "Per-account outbound proxies, including SSH", "Installer verifies a SHA-256 checksum"],
"install": "bash -o pipefail -c 'curl -fsSL https://raw.githubusercontent.com/eggstack/eggpool/main/scripts/install.sh | bash'", "tech": ["Rust", "OpenAI API", "Anthropic API", "SQLite", "TOML"],
"why": "Removed the absolute LAN-only claim; the README documents a default all-interface bind and recommends firewall controls."
},
"ainews": {
"summary": "An AI-assisted news pipeline that reads configured RSS and API sources, researches and edits drafts, then sends newsletters.",
"detail": "ainews runs a six-stage pipeline from selection through research, writing, and editing. Stages can use topic notes, related articles, trend memory, and web search; weak drafts and validation failures go to manual review. It supports per-subscriber newsletter topics, an RSS feed, and archive search with SQLite FTS5 plus vector similarity. It needs Redis for background work, SQLite is suited to a single node, and the README recommends human review because writing quality depends on the chosen model.",
"features": ["Six-stage pipeline from selection to finished newsletter", "Weak drafts routed to manual review", "Per-subscriber topic filtering and delivery tracking", "Archive search with SQLite FTS5 and vector similarity", "Webhooks, metrics, cost tracking, admin tokens, and TOTP 2FA"],
"install": "curl -fsSL https://raw.githubusercontent.com/dbowm91/ainews/main/scripts/install.sh | bash", "tech": ["Python", "Flask", "Celery", "Redis", "SQLite", "Docker Compose"],
"why": "Corrected the claim that weak summaries are dropped and removed FastAPI from the stack; the README describes manual review and names Flask."
},
"sdm": {
"summary": "The home for bounded decision semantics: a Cargo workspace for offline inference, training, and evaluation of small decision models.",
"detail": "SDM is a seven-crate Cargo workspace for defining bounded decisions, fitting models, and evaluating them. Runtime loads validated offline artifacts; training handles dataset validation, deterministic group splits, fitting, and evaluation. Policy, authority, and abstention stay with the application, not the library. The README is careful about evidence: results so far are synthetic, no model is qualified or promoted, and crates.io publication awaits a license decision.",
"features": ["Seven-crate workspace for bounded decision semantics", "Offline artifact inference without network or model downloads", "Deterministic group splits, fitting, and evaluation", "Binary, Choice, Score, and Rank heads", "Synthetic results only; no model is qualified or promoted"],
"install": "", "tech": ["Rust", "Cargo workspace", "JSON fixtures", "Git SHA pinning"],
"why": "Corrected the workspace from three crates and Python to seven Rust crates; omitted an install section because no package install is documented."
},
"synvoid": {
"summary": "A multi-process Rust web application firewall and reverse proxy with streaming inspection, rate limits, bot controls, and an operator UI.",
"detail": "SynVoid sits in front of services and handles reverse proxying, streaming WAF inspection, rate limits, connection caps, and bot controls, configured per site in TOML. It has an operator API and UI, Prometheus metrics, and feature-gated DNS and mesh services. A release needs the main executable plus two sandbox jails. Platform boundaries matter: Linux has the strictest isolation, macOS support is experimental and deprecated, and Windows provides process limits only. A plain curl request can receive a tarpit response unless it uses a browser-like user agent.",
"features": ["Streaming WAF inspection", "Per-IP and global rate limits with connection caps", "Per-site TOML configuration and config test mode", "Operator API, UI, and Prometheus metrics", "Feature-gated DNS and mesh services", "Release includes two sandbox jails beside the main binary"],
"install": "cargo build --release", "tech": ["Rust", "TOML", "Prometheus", "HTTP", "TLS"],
"why": "Replaced the unsupported structured-logging claim with documented operational and packaging boundaries."
},
"eggsec": {
"summary": "A security assessment engine for authorized testing: reconnaissance, scans, web fuzzing, WAF evaluation, and load testing with structured reports.",
"detail": "Eggsec is for systems you own or have written permission to test. Scope is evaluated before dispatch; automated modes enforce it, while manual mode has a separate operator-discretion boundary. Quick, web, and full profiles include different checks, with load testing in full; plan previews send no traffic. Reports include JSON, SARIF, JUnit, HTML, and CSV. Loopback needs an explicit opt-in, and the Python bindings remain a pre-1.0 release candidate, not yet on PyPI.",
"features": ["Scope enforcement in automated modes", "Quick, web, and full profiles plus a no-traffic plan", "Reconnaissance, port scanning, web fuzzing, and load testing", "WAF checks for 34 products and evasion resistance", "JSON, SARIF, JUnit, HTML, and CSV reports", "Doctor checks dependencies and platform support"],
"install": "cargo build --release -p eggsec-cli", "tech": ["Rust", "Python bindings", "SARIF", "JUnit", "JSON", "Nmap NSE"],
"why": "Qualified scope enforcement by mode and retained written-authorization and Python-binding caveats from the README."
},
"stegoeggo": {
"summary": "Writes machine-readable rights-reservation metadata and AI-training restriction notices into PNG, JPEG, and WebP images.",
"detail": "Stegoeggo writes rights policy and copyright metadata into image files, including PNG text chunks and JPEG/WebP XMP. An optional best-effort hidden marker adds another evidence channel, and HMAC-authenticated provenance is available. Inspect reads metadata; verify checks whether protection evidence is missing or invalid. Metadata can be stripped, and hidden markers can be damaged by screenshots, crops, resizing, or re-encoding. It is not DRM, a forensic watermark, legal advice, or proof that a model trained on an image.",
"features": ["Rights policy and copyright metadata in PNG, JPEG, and WebP", "Optional best-effort hidden marker", "HMAC-authenticated provenance", "Inspect metadata and verify protection evidence", "Rust library plus a separate arbitrary-payload crate"],
"install": "curl -fsSL https://github.com/eggstack/stegoeggo/releases/latest/download/install.sh | bash", "tech": ["Rust", "PNG", "JPEG", "WebP", "XMP", "HMAC"],
"why": "Replaced the broad integrity-assertion claim with the documented meaning of inspect and verify."
},
"eggchaos": {
"summary": "A deterministic chaos proxy for TCP streams and UDP datagrams, injecting reproducible faults from versioned seeds.",
"detail": "eggchaos injects faults between clients and services using versioned seeds. TCP faults apply to userspace byte streams; UDP faults apply to whole datagrams, and each transport has its own fault set. It is not an IP-layer impairment tool or a TLS interceptor. Faults can be changed while running, and existing connections drain accepted bytes. The project also provides a Toxiproxy v2.12-compatible server and remote SDKs.",
"features": ["Per-connection deterministic faults from versioned seeds", "TCP latency, bandwidth, blackhole, limits, slow close, and slicing", "UDP delay, loss, duplicate, reorder, and corruption", "Live fault-list changes", "Toxiproxy v2.12 compatibility", "Python and TypeScript remote SDKs"],
"install": "cargo install eggchaos-cli --version 0.2.0 --locked", "tech": ["Rust", "TCP", "UDP", "TOML", "Toxiproxy"],
"why": "Removed unsupported claims about reproducing named failure modes and being designed specifically for regression suites."
},
"i2pr": {
"summary": "An experimental I2P router in Rust. It is not production-ready and makes no anonymity, privacy, or censorship-resistance claims.",
"detail": "i2pr provides commands to check configuration, generate and inspect identities, and run the router; dry-run touches neither network nor stored state. It supports SAM STREAM sessions; STREAMING, DATAGRAM, and RAW session styles are rejected. I2CP, I2PControl, and service tunnels are off by default, and NTCP2 is experimental. The browser console is read-only and disabled by default. Keep the data directory at mode 0700. The README says it is unsuitable for security-sensitive workloads; a localhost result is not evidence of router-to-router interoperability.",
"features": ["Config check, identity generate/inspect, and run commands", "Dry-run without network or persistent-state changes", "SAM 3.3; I2CP, I2PControl, and service tunnels off by default", "Read-only browser console, disabled by default", "Experimental NTCP2 transport", "No anonymity or censorship-resistance claim"],
"install": "cargo build --locked -p i2pr-daemon --bin i2pr", "tech": ["Rust", "I2P", "SAM 3.3", "I2CP", "I2PControl", "NTCP2", "TOML"],
"why": "Removed the Anonymity topic from the prose; the README explicitly disclaims anonymity and privacy claims."
},
"eggress": {
"summary": "A Rust proxy framework with Python bindings and a CLI, aiming for practical compatibility with Python pproxy.",
"detail": "eggress provides SOCKS5 and mixed HTTP/SOCKS5 listeners, authenticated listeners, and upstream chains. It has a Python embedding API, a Rust embedding crate, and a pproxy-shaped compatibility binary with translation and check commands. Compatibility is feature-by-feature, with differences and platform limits documented. SSH and HTTP/3 are opt-in, daemon mode is Linux-only, SOCKS BIND is refused, and HTTPS uses CONNECT tunneling rather than MITM.",
"features": ["SOCKS5 and mixed HTTP/SOCKS5 listeners with chains", "Python service API and Rust embedding crate", "pproxy compatibility binary with translate/check commands", "Compatibility matrix against pproxy 2.7.9", "SSH and HTTP/3 opt-in; daemon mode Linux-only", "HTTPS CONNECT tunneling, not interception"],
"install": "cargo install eggress-cli --locked", "tech": ["Rust", "Python", "SOCKS5", "HTTP proxy", "QUIC"],
"why": "Qualified the compatibility claim; the README lists intentional differences, platform limits, and refused features."
},
"eggtunnel": {
"summary": "A reverse tunnel library and CLI: the client dials out, and the server exposes approved services through loopback listeners.",
"detail": "eggtunnel lets a client behind NAT dial a reachable server; the server exposes approved local services through its own loopback listeners. Each accepted external connection gets its own TLS data connection. The Rust library can use the caller's Tokio runtime. Its check command validates structure only: it opens no socket and does not parse the certificate, so a passing check does not prove the tunnel will work. Local test certificates need an end-entity certificate and a PKCS#8 key. The client retries silently while waiting for an authenticated session.",
"features": ["Client dials out; server binds loopback per service", "One TLS data connection per external connection", "Rust library uses the caller's Tokio runtime", "Token supplied through environment", "Config check is structural only"],
"install": "cargo build --locked --release -p eggtunnel-cli", "tech": ["Rust", "Tokio", "TLS", "TCP", "TOML"],
"why": "Removed the unsupported shared-networking-core claim and qualified what the check command validates."
},
"wg-basic": {
"summary": "A Linux WireGuard appliance in one Rust binary: unprivileged serve owns desired state, while privileged netd applies it to the kernel.",
"detail": "The database is authoritative; netd never opens it and receives typed local-IPC messages from serve, which owns state and the management HTTP surface. The quickstart is loopback-only and needs neither root nor namespaces, but real networking requires netd as root. Native systemd installation and lifecycle qualification cover named x86_64 and aarch64 release artifacts. The loopback quickstart reports degraded without netd. Production update commands remain fail-closed, so releases require a fresh install. The HTTPS/GitHub installer is a lower-assurance bootstrap; artifacts are unsigned and have no trust root, so verify the published SHA-256 checksums.",
"features": ["serve owns SQLite state; netd applies it to the kernel", "Typed local IPC between processes", "Management HTTP API, operator UI, and health endpoint", "Client enrollment with config and QR export", "Qualified systemd install on x86_64 and aarch64", "Fail-closed updates; unsigned release artifacts"],
"install": "cargo build --locked", "tech": ["Rust", "Linux", "WireGuard", "SQLite", "systemd"],
"why": "Used the README's one-binary description and clarified that the rootless loopback quickstart does not describe real networking."
},
"eggprobe": {
"summary": "JSON-first network diagnostics: a typed plan and report contract, with the binary as a thin adapter that owns no networking.",
"detail": "eggprobe runs DNS, TCP, TLS, HTTP, and routed probes from plans, then emits JSON or NDJSON reports. The core owns the contract and probing; the binary is a presentation adapter. Plans can be supplied singly, in arrays, in bundles, or through stdin. Compare reports separate latency distributions for direct and routed plans, and route credentials are redacted. Route observations are direct-only; they are not a guarantee of the kernel’s policy-route selection. ICMP echo, direct UDP checks, traceroute, and active path-MTU discovery are reserved but currently unsupported. The README distinguishes the qualified v0.1.1 release from unreleased work on main.",
"features": ["DNS, TCP, TLS, HTTP, route, and combined check commands", "JSON and NDJSON plans and reports", "Compare direct and routed latency distributions", "Route credentials redacted from reports", "Reserved probe families return typed unsupported results"],
"install": "cargo build --locked --release", "tech": ["Rust", "Eggfetch", "Eggress", "DNS", "TLS", "HTTP/2", "JSON"],
"why": "Replaced cargo-install and stable claims with the documented source build and qualified-release boundary."
},
"eggbench": {
"summary": "A local experiment and evidence system: write a plan, run a workload, and get an immutable .eggb bundle to compare offline.",
"detail": "A versioned plan resolves against typed driver capabilities, the workload runs through explicit trial lifecycles, and the result is finalized into an immutable .eggb bundle. Comparing two finished bundles is a separate deterministic offline step; the runner does not decide whether a change was an improvement. Security qualification is a separate command family that produces a receipt, not a bundle. Paired experiments with a network path are intentionally rejected.",
"features": ["Versioned plans resolved against driver capabilities", "Managed workloads with explicit trial lifecycles", "Immutable .eggb evidence bundles", "Deterministic offline comparison of finished bundles", "Separate security-qualification workflow and receipt", "Optional Gregg and Prometheus telemetry"],
"install": "cargo build --release -p eggbench-cli --features eggstack-path --locked", "tech": ["Rust", "JSON", "EggServe", "Eggfetch", "Eggress", "Eggchaos", "Prometheus"],
"why": "Removed the claim that controls are part of one artifact and documented the rejected paired-network case."
},
"snip-it": {
"summary": "A terminal snippet manager: keep commands in plain TOML, find them with fuzzy search, and fill in placeholders when you run one.",
"detail": "snip-it stores commands as readable TOML files. Its keyboard-driven TUI searches, runs, copies, and inspects snippets; placeholders can have defaults or choices, and libraries keep collections separate. Optional self-hosted sync encrypts snippet content with AES-256-GCM, while IDs, timestamps, device IDs, deletion markers, and the API key travel in the clear. The README is blunt: snp run executes the expanded command through your shell exactly as stored. This is not a sandbox or secrets manager.",
"features": ["Plain TOML snippets you can edit without the tool", "Fuzzy search across libraries", "Variable placeholders with defaults and choices", "Libraries, themes, and shell integration", "Optional self-hosted sync with encrypted content", "Deterministic, non-executing get command"],
"install": "cargo install snip-it", "tech": ["Rust", "TOML", "Terminal UI", "AES-256-GCM", "Shell integration"],
"why": "Qualified sync encryption to match the README: content is encrypted, but metadata and the API key are not."
},
"gregg": {
"summary": "A terminal monitor for CPU, memory, load, and disk across LAN-connected machines.",
"detail": "Gregg has a daemon on each host exposing a read-only JSON API and a client daemon that polls the configured fleet for the TUI. It can show CPU, memory, swap, load, disk, and optional frequency and network throughput. TUI windows share polling through the client daemon. Optional cron status and history depend on the remote daemon supporting those routes. This is a private-network tool: the host API has no TLS, authentication, or rate limiting, so keep it on a trusted LAN.",
"features": ["Host daemon with read-only JSON API", "Client daemon polls configured hosts", "CPU, memory, swap, load, and disk", "Optional throughput and cron history", "Update, status, restart, and uninstall commands", "Private network only; no TLS or authentication"],
"install": "cargo install gregg --locked", "tech": ["Rust", "Terminal UI", "HTTP", "JSON", "LAN"],
"why": "Removed unsupported refresh-speed and SSH claims; the README documents a networked HTTP JSON API."
},
"eggreplay": {
"summary": "Records real HTTP traffic and replays it offline, so tests do not need the origin server running.",
"detail": "eggreplay records HTTP/1.1 exchanges into .eggr fixtures and serves them back offline. It owns matching, scenarios, redaction, and reports, while delegating transport to Eggfetch, EggServe, and Eggress. It can compare a live candidate with a recorded baseline; test fails on differences and writes JSON or JUnit. A recorded flow is consumed once, identical repeats get 409, and Date differences can surface because there is no comparison-level header ignore. HTTP/2 and gRPC are opt-in experiments.",
"features": ["Records HTTP/1.1 exchanges into .eggr fixtures", "Offline replay server", "Compare live candidate against recorded baseline", "Structural redaction, scenarios, and near-miss reporting", "JSON and JUnit regression reports", "HAR 1.2 import/export with loss report"],
"install": "cargo install --path crates/eggreplay-cli", "tech": ["Rust", "HTTP/1.1", "JSON", "Eggfetch", "EggServe", "Eggress"],
"why": "Named the transport components documented in the README instead of an unspecified shared core."
},
"eggserve": {
"summary": "A hardened static file server and reusable serving library with safer defaults than python -m http.server.",
"detail": "EggServe defaults to loopback binding and confined paths; symlinks, dotfiles, and directory listings are off by default. Public binding and directory listing are opt-in. It provides a Python package and CLI, a familiar http.server-shaped API, and a Rust core for composition. HTTP/1 is supported; HTTP/2 and HTTP/3 are opt-in experimental transports.",
"features": ["Loopback binding and confined paths by default", "No symlinks, dotfiles, or directory listings by default", "Python package, CLI, and http.server-shaped API", "Composable Rust core", "HTTP/1 supported; HTTP/2 and HTTP/3 experimental"],
"install": "pip install eggserve", "tech": ["Python", "Rust", "HTTP/1", "PyPI", "crates.io"],
"why": "Removed an unsupported claim that EggServe is the local server base for other tools; corrected Python install instructions."
},
"eggfetch": {
"summary": "An async HTTP client engine in Rust with Python bindings and a CLI; HTTP/3 is still experimental.",
"detail": "Eggfetch's Rust core supports HTTP/1.1 and HTTP/2, with experimental HTTP/3. It handles streaming bodies, connection pooling, phase-aware timeouts, transport metrics, rustls TLS, and HTTP, HTTPS, and SOCKS5 proxies. Python offers synchronous and asyncio APIs, an HTTPX-compatible facade, and releases the GIL while the synchronous API waits on the engine. Cookies, auth, multipart, compression, retries, and redirects are included.",
"features": ["HTTP/1.1 and HTTP/2; experimental HTTP/3", "Streaming, backpressure, trailers, and connection pooling", "rustls TLS, CA roots, and mutual TLS", "HTTP, HTTPS, and SOCKS5 proxies", "Sync/async Python APIs and HTTPX-compatible facades", "Cookies, auth, multipart, compression, retries, redirects"],
"install": "pip install eggfetch\ncargo install eggfetch-cli", "tech": ["Rust", "Tokio", "Hyper", "rustls", "Python", "asyncio"],
"why": "Corrected the CLI package name to eggfetch-cli and removed an undocumented shared-core claim."
},
"cargo-cleanme": {
"summary": "Finds reclaimable Cargo build artifacts and cleans them through Cargo, never by deleting directories behind Cargo's back.",
"detail": "cargo-cleanme proves ownership before cleaning and refuses directories it cannot prove are its own; recent activity is protected. Cleaning goes through Cargo. Bare cargo cleanme cleans by default; scan is the read-only view. A dry-run does not spawn Cargo, and JSON output is a versioned automation contract. It is pre-1.0, so CLI and JSON changes may break in any 0.x release. Checksums establish integrity, not authenticity; macOS binaries are unsigned and not notarized.",
"features": ["Cleans through Cargo rather than deleting directories directly", "Ownership proofs for shared and uncertain artifact directories", "Read-only scan and dry-run without spawning Cargo", "Versioned JSON output", "Interactive and full-reconciliation modes", "Pre-1.0; JSON schema may change"],
"install": "cargo install cargo-cleanme --locked", "tech": ["Rust", "Cargo", "JSON"],
"why": "Removed speed and repeat-safety claims and corrected the license/locked install details to the README."
},
"eggcalc": {
"summary": "A calculator that understands natural language, unit conversions, complex numbers, and mathematical functions.",
"detail": "Eggcalc is pure Python and uses only the standard library. It evaluates an AST instead of calling eval and blocks dangerous operations. Use it as a CLI, Python library, or MCP server; the CLI includes a REPL, JSON output, and explain mode. The README documents 83 tools across 21 MCP categories and several library APIs. It requires Python 3.11 or later. Configuration is executable Python loaded from the working directory, so read it before using it. The smaller agent-core surface is experimental; the README recommends full for general agents.",
"features": ["Natural-language arithmetic, units, and complex numbers", "AST evaluation without eval", "CLI with REPL, JSON, and explain mode", "Python APIs: raw, fast-path, cached, async, timeout", "MCP server with 83 tools across 21 categories", "Custom constants, functions, and units"],
"install": "pip install eggcalc", "tech": ["Python", "Standard library", "AST", "MCP", "PyPI"]
},
"nl-clicalc": {
"summary": "An archived Python calculator repository whose README is titled eggcalc.",
"detail": "GitHub marks this repository archived. Its README is titled eggcalc and describes a pure-Python calculator with natural-language math, unit conversion, an AST evaluator, CLI, library, and MCP surfaces. The README does not explain the repository's archive status or say that another repository supersedes it.",
"features": ["Archived on GitHub", "Natural-language arithmetic and unit conversion", "AST evaluator without eval", "CLI, Python library, and MCP interfaces", "Standard-library Python implementation"],
"install": "", "tech": ["Python", "Standard library", "AST", "MCP"],
"why": "Removed the claim that the README documents supersession; the README is titled eggcalc and does not mention nl-clicalc."
},
"eggpass": {
"summary": "A local proxy that lets OpenAI-compatible clients talk to Grok and ChatGPT using your own subscriptions.",
"detail": "Eggpass signs in to Grok and ChatGPT over OAuth, then serves an OpenAI-compatible local endpoint. Client keys are optional; until one is issued, anything on the machine can use the endpoint, and /health is never authenticated. The model list reflects the providers you have signed in to. It requires a Grok subscription, a ChatGPT plan, or both; it does not use provider API keys.",
"features": ["OAuth with your own Grok or ChatGPT subscription", "Local OpenAI-compatible endpoint", "Client keys stored as salted hashes", "Chat Completions, Responses, streaming, and tool calls", "Live model list from signed-in providers", "Unauthenticated on the machine until a client key is issued"],
"install": "cargo install eggpass --git https://github.com/eggstack/eggpass", "tech": ["Rust", "OAuth", "OpenAI API", "HTTP"]
},
"blog": {
"summary": "The blog you are reading: a self-hosted Flask CMS with Markdown posts, newsletter, feeds, search, comments, and a themed dashboard.",
"detail": "DevLog runs on SQLite without external services in its base setup; PostgreSQL is experimental, while SMTP and Redis are optional integrations. It has a Markdown editor with autosave, scheduling, and revisions; pages, tags, series, comments, RSS, Atom, JSON Feed, newsletter, and SQLite FTS5 search. The admin includes themes, media, subscribers, and an audit log, with a CLI, REST API, and encrypted backups. It binds to 127.0.0.1:5000; public access needs a TLS-terminating reverse proxy.",
"features": ["Markdown editor, autosave, scheduling, and revisions", "Pages, tags, series, comments, and custom slugs", "RSS, Atom, JSON Feed, newsletter, and signed webhooks", "SQLite FTS5 search with snippets and BM25", "Themed admin, media library, subscribers, and audit log", "CLI, REST API, health endpoints, and encrypted backups"],
"install": "docker compose --profile production up -d --build", "tech": ["Python", "Flask", "SQLite", "FTS5", "Docker"],
"why": "Removed the unsupported hashed-password claim and clarified optional versus experimental services."
},
"eggpack": {
"summary": "The producer side of a release: a versioned contract becomes a plan, deterministic workflow, and draft release — never a published one.",
"detail": "Eggpack turns a release contract into a plan, CI graph, draft identity, and deterministic GitHub Actions workflow. It can check a checked-in workflow for drift and expand contract fields for consumers. It never publishes: the draft is staged on the existing tag, and publication remains a human action. The documented commands are local file-in/file-out; they do not run a real build or need a network token.",
"features": ["Versioned release contract to plan and CI graph", "Deterministic GitHub Actions workflow generation", "Read-only workflow drift check", "Contract field expansion for consumers", "Draft-only release construction", "Local file-in/file-out commands"],
"install": "cargo build -p eggpack-cli", "tech": ["Rust", "Git", "GitHub Actions", "JSON", "TOML"],
"why": "Removed installer-construction claims; the README documents release-plan and workflow generation."
},
"eggup": {
"summary": "A Rust library for safe local updates of application artifacts, with verification, rollback, and recovery outcomes.",
"detail": "Eggup stages artifacts in owner-private directories, verifies staged bytes against declared SHA-256, and requires every member to be verified before replacement. At commit it re-proves destination ownership and re-hashes under a lock. Outcomes are explicit: Committed, RolledBack, or RecoveryRequired. Checksums show integrity, not authenticity. It is a crate ecosystem with acquisition and service-lifecycle adapters, not a version-discovery command.",
"features": ["Private staging and SHA-256 verification", "Every artifact member verified before replacement", "Ownership re-proved and hashes checked under lock", "Committed, RolledBack, or RecoveryRequired outcomes", "Acquisition adapters including Eggfetch and curl", "Integrity evidence, not authenticity"],
"install": "cargo run -p eggup-core --example one_member", "tech": ["Rust", "SHA-256", "sha2"],
"why": "Removed undocumented version discovery and running-binary replacement claims; retained the integrity/authenticity boundary."
},
"eggwork": {
"summary": "A fixed-target remote execution fabric: choose one node, send a bounded request, and receive machine-readable lifecycle events.",
"detail": "Eggwork runs a bounded request on a machine the caller selects; it is not a scheduler, so queues, worker selection, fairness, and retry stay with the caller. Mutual TLS protects the control plane. Linux isolation depends on runtime-probed host capabilities and a trusted helper; Windows executes without isolation. The system includes durable leases, workspace transfer, artifact capture, retention, and deployment. Whole-AgentRun remote work is deferred, and bootstrap scripts are first-install only.",
"features": ["Mutual-TLS control plane for bounded requests", "Lifecycle events, terminal state, and declared artifacts", "Runtime-probed Linux isolation", "Leases, workspace transfer, and artifact capture", "Not a scheduler; queueing and retry stay with caller", "Windows executes but does not isolate"],
"install": "cargo build --locked -p eggwork-server --bin eggworkd", "tech": ["Rust", "mTLS", "JSON", "Landlock", "cgroups v2"],
"why": "Replaced implied worker coordination with the README's fixed-target, non-scheduler boundary."
},
"eggplan": {
"summary": "Repository-local planning and evidence: bounded plans, derived readiness, observations, and closure assessed from structured state.",
"detail": "Eggplan keeps plans beside the repository they describe. It derives item readiness from dependencies, accepts observations through provider adapters, and assesses closure from structured state. It does not execute work or record evidence itself: a host program must run tests, normalize results, and append observations. Assessment needs an explicit provider policy; there is no default trusted provider, and mutations name the expected revision.",
"features": ["Bounded repository-local plans and items", "Dependency readiness derived from the graph", "Observations through provider adapters", "Closure assessed from structured state", "Revision-guarded mutations", "CLI does not execute work or record evidence"],
"install": "cargo build --locked -p eggplan-cli", "tech": ["Rust", "Git", "JSON", "Markdown"],
"why": "Removed unsupported ordered-work-order and shared-worker claims; documented the evidence-writing boundary."
},
"eggsec-nse": {
"summary": "A standalone Lua runtime for Nmap-style scripts. Its controls do not replace application authorization or operating-system isolation.",
"detail": "eggsec-nse provides a Rust-hosted runtime for supported Nmap Scripting Engine categories, not full Nmap NSE or nselib parity. Profiles range from manual permissive use to agent- and CI-safe modes. Source resolution rejects symlink escapes and enforces size and extension limits; per-run providers control clock, randomness, and environment access. The README shows a Cargo dependency on version 0.3 with the nse feature enabled. It is explicit that profiles are not authorization or scope enforcement for the embedding application, and runtime controls do not replace OS isolation for untrusted scripts. Version 0.3 is not complete protocol-wide scope enforcement.",
"features": ["Standalone runtime for supported NSE script categories", "Manual, agent-safe, and CI-safe profiles", "Source resolution rejects symlink escapes and oversized files", "Per-run clock, randomness, and environment providers", "Capability checks for network, filesystem, and process helpers", "Not a substitute for OS isolation or scope enforcement"],
"install": "", "tech": ["Rust", "Lua", "NSE", "SSH2"],
"why": "Removed claims that Eggsec embeds an isolated runtime; the README describes a standalone runtime and explicitly disclaims OS-isolation guarantees."
},
"i2pr-tc": {
"summary": "A BitTorrent backend for I2P. Protocol work exists, but there is no frontend, product entry point, or managed router integration yet.",
"detail": "i2pr-tc contains bencode, metainfo, magnets, BitTorrent v1, verified piece writes, metadata acquisition, bounded peer discovery, and a Transmission-compatible RPC adapter. An I2P DHT implementation is conditionally closed. It is not runnable as a product: there is no frontend or process entry point, and managed i2pr integration is absent. Live qualification is incomplete; the shared Destination has been tested against an in-memory SAM service, not a live peer network.",
"features": ["Bencode, metainfo, magnets, and BitTorrent v1", "Verified piece writes and durable torrent state", "SAM shared Destination with STREAM, DATAGRAM, and RAW", "Metadata acquisition and bounded peer discovery", "Transmission-compatible RPC adapter", "Backend only; not runnable as a product yet"],
"install": "", "tech": ["Rust", "BitTorrent", "SAM 3.3", "PEX", "Transmission RPC"],
"why": "Removed claims of working i2pr tunnel integration and shared router identity; README says integration is absent."
},
"i2pr-sam": {
"summary": "A clean-room Rust SAM client, deliberately separate from the i2pr router; Java I2P is the only router qualified so far.",
"detail": "i2pr owns its SAM server adapter; this repository owns the reusable client side: protocol syntax, session state, and child tunnel lifecycle. It includes a runtime-neutral crate, Tokio async client, blocking facade, and datagram transports. The live interoperability matrix passes against Java I2P, the only router qualified; no cross-router claim is made. The project is pre-1.0, unpublished, and has not selected a license.",
"features": ["Runtime-neutral SAM protocol and session crate", "Tokio async client and blocking facade", "UDP forwarding and control-socket datagrams", "Shared-owner child-session lifecycle", "Conformance runner and interoperability harness", "Java I2P is the only qualified router"],
"install": "", "tech": ["Rust", "Tokio", "SAM v3", "I2P", "UDP"],
"why": "Removed the claim that any router is supported; README qualifies Java I2P only and describes i2pr as a separate server-side project."
},
"i2pr-irc": {
"summary": "An IRC bouncer for I2P: one live upstream owner per network, with multiple local clients able to attach.",
"detail": "i2pr-irc keeps an upstream IRC connection for each network while clients come and go. History is bounded, and each client has its own cursor; non-idempotent commands are not replayed after a disconnect. It supports IRC and IRCv3, including legacy servers without CAP or SASL. Upstream traffic is I2P-only; there is no clearnet connector. The daemon is local-only, with an operator token and local authentication. Optional SQLCipher encrypts the database, and OTR payloads pass through byte-exactly without the bouncer holding keys or plaintext.",
"features": ["One live upstream owner per network", "Bounded history and per-client cursors", "IRC/IRCv3 including no-CAP/no-SASL servers", "I2P-only traffic through a SAM 3.1 provider", "Optional SQLCipher for the database", "Local-only daemon with operator token"],
"install": 'cargo run -p i2pr-irc-daemon -- --config "$HOME/.config/i2pr-irc/daemon.conf" run', "tech": ["Rust", "IRC", "IRCv3", "SAM 3.1", "SQLite", "SQLCipher"],
"why": "Clarified that ownership is per network and removed the unsupported current managed-app integration claim."
},
"i2pr-mail": {
"summary": "A backend-first mail client for I2P services, with Postman-compatible POP3/SMTP scope and no direct networking yet.",
"detail": "i2pr-mail's intended boundary includes Postman-compatible POP3 receipt, SMTP submission, durable local mail state, MIME parsing/building, and a frontend-neutral API. Direct networking is not implemented; runtime integration is tested with scripted in-memory transport, entirely offline. Lower crates are guarded against network, filesystem, and async capabilities. A graphical frontend and direct clearnet delivery are outside the current foundation.",
"features": ["Postman-compatible POP3 receipt and SMTP submission", "Durable local mail state and MIME support", "Frontend-neutral application API", "Zero-dependency sans-I/O SAM 3.1 codec", "Scripted in-memory transport tests", "Lower crates guarded from network/filesystem/async access"],
"install": "", "tech": ["Rust", "POP3", "SMTP", "MIME", "SAM 3.1"],
"why": "Removed claims of implemented router transport and identity sharing; README says direct host networking is not implemented."
},
"optimizations": {
"summary": "A small scratch repository: benchmarks for random-string generator variants, plus an obfuscated script and an annotated counterpart.",
"detail": "There is no README, so this description sticks to the files in the repository. benching.py times several versions of a random-string generator and keeps the results in a table. soup.py is an obfuscation experiment; soupexplained.py is its annotated counterpart. There is no package or license information, and this is not a general-purpose optimization library.",
"features": ["Benchmark variants of one random-string generator", "Timing results kept beside the code", "Obfuscated script and annotated counterpart", "No README, package, or license information"],
"install": "", "tech": ["Python"],
"why": "Replaced broad reusable-optimization claims with the three-file repository contents; no README/license/package is present."
}
}

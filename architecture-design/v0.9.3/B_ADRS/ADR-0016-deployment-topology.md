# ADR-0016: Deployment Topology — Docker Compose on One Host with Managed Data Services

**Status:** Proposed (2026-11-23; amended in package 0.9.1 — decision 9 host profiles, R2-09) · **Relates to:** master prompt §2 (Docker), traceability row "Containerization, rate limiting, caching" · **Decisions:** D-14, D-15, D-16, D-22, D-23

## Context

Docker is required; microservices and Kubernetes are not allowed. The deployment host and the network path to the IIT endpoints are not specified (V-33). Data services are managed (Supabase, Qdrant Cloud, optional Langfuse Cloud). The owner currently works on a Windows workstation; the session environment reports Windows 11 Enterprise build 10.0.26200 (recorded, not yet a host check). Docker Desktop's WSL 2 backend runs Linux containers on Windows 11 23H2 (build 22631) or later with WSL ≥ 2.1.5, hardware virtualization and 8 GB RAM; its commercial use in larger enterprises requires a paid subscription **[C]** (E-35). Container egress is created by the host's `com.docker.backend` process with the host networking stack, so it follows the host's VPN and proxy configuration **[C]** (E-36); WSL's mirrored networking mode improves VPN compatibility for engines running inside WSL **[C]** (E-37); Docker Engine itself is Apache-2.0 **[C]** (E-38). Whether the IIT endpoints are reachable from a container on this workstation cannot be known without measuring it.

## Decision

1. **One image** `cii:<git-sha>` built from `python:3.12-slim` (D-30), dependencies installed from a lock file, non-root user `cii` (UID 10001), no secrets baked in, `HEALTHCHECK` defined.
2. **Compose services** (`docker-compose.yml`): `migrate` (one-shot), `app` (Streamlit on 8501, headless, usage stats off, XSRF protection on), `worker` (job runner; exactly one replica). `app` and `worker` depend on `migrate` completing successfully.
3. **Secrets**: `.env` file outside the repository for non-file settings; the IIT CA bundle (and a corporate root CA if the network re-signs TLS, P-HOST-07) and any key files mounted read-only at `/run/secrets/`; `.env.example` documents every variable without values.
4. **Volumes**: `/var/lib/cii/tmp` (download/staging, size-capped, cleaned by retention GC) as a named Docker volume; `/var/lib/cii/artifacts` only for the local object-store adapter (development).
5. **Network egress** from the host: `www.sec.gov`, `data.sec.gov` (worker only), IIT endpoints (possibly via institute network/VPN, D-23), Supabase (PostgreSQL session pooler or direct port, Storage S3 endpoint), Qdrant Cloud, Langfuse Cloud (if approved). Ingress: only the Streamlit port, published on `127.0.0.1` unless TLS termination and the access gate (D-22) are in place — Docker Desktop publishes on all interfaces by default (E-36, P-HOST-09).
6. **Development profile** (`docker-compose.dev.yml`): adds `postgres:16` and optionally `qdrant/qdrant` containers, uses the local object store and the local tracer. CI uses the same profile with a fake LLM and a recorded SEC fixture server.
7. **Health**: Streamlit health endpoint (path verified against the pinned Streamlit version at M1); worker heartbeat row updated every 30 s and shown on the admin page.
8. **Free-tier keep-alive** (only if D-14/D-15 keep free plans): the worker's scheduler performs a lightweight read against Supabase and Qdrant every 24 h so inactivity suspension is not triggered; the rebuild procedure from object storage remains the recovery path (G §9.4).
9. **Host profiles, evaluated in order** (D-23). The image and Compose files are identical in every profile; only the engine differs.

   | Profile | Host | Container engine | Chosen when |
   |---|---|---|---|
   | **H1** | current Windows 11 workstation | Docker Desktop, WSL 2 backend, Linux containers | P-HOST-01…10 pass and the owner confirms Docker Desktop licensing/device policy for this use |
   | **H2** | same workstation | Docker Engine installed inside a WSL 2 Linux distribution (no Docker Desktop); WSL `networkingMode=mirrored` if NAT mode breaks VPN egress | Docker Desktop not licensed or not permitted, or H1 egress fails while the WSL distro's egress works |
   | **H3** | separate Linux host (IIT VM, campus machine or cloud VM) | Docker Engine | P-HOST-05/06 fail on H1 and H2 (e.g. IIT endpoints reachable only from the campus network), or the workstation cannot stay online for scheduled jobs and the demo |

   Host checks are specified in `specs/integration_preflight.v1.1.yaml` (`host`) and run before the other preflight targets; P-HOST-05/06 run **from inside a container started from the CII image**, because reachability from the Windows host itself does not prove container reachability. The chosen profile, the measured results and the owner's licence/policy confirmation are recorded in the preflight report.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Streamlit Community Cloud | Does not run the worker container; cannot hold the SEC egress lock or custom CA mounts reliably. |
| Kubernetes / Helm | Forbidden and unnecessary. |
| Self-hosted PostgreSQL/Qdrant in Compose for production | Contradicts the fixed choice of Supabase and Qdrant Cloud; kept for development only. |
| Requiring a separate Linux machine up front (package 0.9.0 default) | Unnecessary cost and delay if the current workstation passes the host checks; kept as profile H3. |
| Running the Python processes directly on Windows without containers | Violates the Docker requirement and diverges from CI. |

## Consequences

* Positive: one-command deployment, reproducible images, minimal moving parts; no extra machine unless measurements require it.
* Negative: single host = single point of failure; a workstation host adds sleep, VPN and update risks (R-27) and a licensing question (R-28) — acceptable for capstone scope with the runbook and the H2/H3 fallbacks (rebuild is documented).

## Verification

* M1: P-HOST-01…10 recorded for the chosen profile; integration preflight passed on that host.
* M9 deployment checklist (N §7): image scan, non-root, read-only secrets, health checks, no SEC egress from `app`, access gate active, ports bound to localhost unless TLS + gate, `.env` not in image or repository; runbook includes the Windows sleep/VPN checklist when H1 or H2 is used.

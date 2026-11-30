# CII local development image (UI, API, worker and local tooling). NOT a production image:
# it contains the synthetic test fixtures used by the "demo" profile and runs as a non-root user.
# Base image pinned by digest; Python dependencies installed from the hash-locked uv.lock.
#
# Behind a TLS-intercepting proxy, pass its CA for the build only (it is not kept in the image):
#   docker build --secret id=build_ca,src=/path/to/proxy-ca.pem --build-arg HTTPS_PROXY=... -f docker/Dockerfile .
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"

# The slim image already ships the openssl CLI used by docker/make-local-certs.sh.
RUN --mount=type=secret,id=build_ca,required=false \
    if [ -s /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir "uv==0.11.32" \
 && useradd --create-home --uid 10001 cii

WORKDIR /srv/cii

# Dependencies first (cached layer): runtime + UI + tokenizer extras, exactly as uv.lock resolves them.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=secret,id=build_ca,required=false \
    if [ -s /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca UV_NATIVE_TLS=1; fi; \
    uv sync --locked --no-install-project --no-dev --extra ui --extra tokenizer

COPY . .
RUN --mount=type=secret,id=build_ca,required=false \
    if [ -s /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca UV_NATIVE_TLS=1; fi; \
    uv sync --locked --no-dev --extra ui --extra tokenizer \
 && mkdir -p /data/objects /data/work \
 && chown -R cii:cii /data /srv/cii

USER cii
EXPOSE 8000 8501
CMD ["python", "-m", "cii.api.main"]

FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

USER root
ARG QDRANT_VERSION=1.17.0
# This project uses npm, not Yarn. Remove the inherited unused Yarn apt source
# rather than disabling signature verification when its signing key expires.
RUN rm -f /etc/apt/sources.list.d/yarn.list /etc/apt/sources.list.d/yarn.sources \
    && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    mariadb-server mariadb-client postgresql postgresql-client redis-server \
    tesseract-ocr tesseract-ocr-eng poppler-utils curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# Codespaces Linux x86_64, fresh Qdrant data only. Native binary; no Docker daemon.
RUN test "$(uname -m)" = x86_64 && mkdir -p /tmp/qdrant-download \
    && curl --fail --show-error --silent --location --retry 3 \
       "https://github.com/qdrant/qdrant/releases/download/v${QDRANT_VERSION}/qdrant-x86_64-unknown-linux-gnu.tar.gz" \
       -o /tmp/qdrant-download/qdrant.tgz \
    && tar -xzf /tmp/qdrant-download/qdrant.tgz -C /tmp/qdrant-download \
    && install -m 0755 /tmp/qdrant-download/qdrant /usr/local/bin/qdrant \
    && rm -rf /tmp/qdrant-download
USER vscode

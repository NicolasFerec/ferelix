# =============================================================================
# Stage 1: Build frontend
# =============================================================================
FROM node:26.15.0-slim AS frontend-builder

# Install pnpm
RUN npm install --global --allow-scripts=pnpm pnpm@12.29.0

WORKDIR /build

# Copy frontend package files first for better caching
COPY clients/web/package.json clients/web/pnpm-lock.yaml clients/web/pnpm-workspace.yaml ./
COPY clients/web/patches/ ./patches/
RUN pnpm install --frozen-lockfile

# Copy frontend source and build
COPY clients/web/ ./
RUN pnpm build

# Trixie's SQLite 3.46.1 predates the WAL-reset fix. Build only the shared
# library for the target architecture, leaving the compiler out of the image.
FROM debian:trixie-slim AS sqlite-builder
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev unzip curl ca-certificates
RUN set -eu; \
    curl -fsSL --retry 3 https://sqlite.org/2026/sqlite-amalgamation-3550000.zip -o sqlite.zip; \
    echo "c3408626159420e3096ff78825648787eb92e3e1250ecbae1ea096cfeb1fd782  sqlite.zip" | sha256sum -c -; \
    unzip -q sqlite.zip; \
    gcc -O2 -fPIC -shared -Wl,-soname,libsqlite3.so.0 -DSQLITE_ENABLE_FTS5 -DSQLITE_ENABLE_RTREE \
        -DSQLITE_ENABLE_COLUMN_METADATA -DSQLITE_MAX_VARIABLE_NUMBER=250000 \
        sqlite-amalgamation-3550000/sqlite3.c -o /libsqlite3.so.0 -lm -ldl -pthread

FROM python:3.15.3-slim-trixie AS python-base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# Keep uv, binutils and the lock file out of the runtime. Virtualenv scripts
# contain absolute paths, so build with the same Python and path as the server.
FROM python-base AS python-builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends binutils
COPY server/pyproject.toml server/uv.lock ./
RUN uv sync --locked --no-default-groups --no-cache --compile-bytecode && \
    find .venv -type f -name '*.so' -exec strip --strip-debug {} + && \
    find .venv/lib/python*/site-packages/numpy -type d -name tests -prune -exec rm -rf {} +

FROM python-base AS runtime

# Stable Mesa 25.0 crashes on WSL D3D12. Follow signed Trixie backports
# for Mesa only (individual revisions rotate out of the archive).
RUN set -eu; \
    printf '%s\n' 'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] http://deb.debian.org/debian trixie-backports main' > /etc/apt/sources.list.d/ferelix-mesa.list; \
    apt-get update --error-on=any; \
    # Apple and Qualcomm SoC Vulkan drivers only apply to ARM here.
    if [ "$(dpkg --print-architecture)" = amd64 ]; then \
        for driver in asahi freedreno; do \
            echo "path-exclude=/usr/lib/*/libvulkan_${driver}.so"; \
            echo "path-exclude=/usr/share/vulkan/icd.d/${driver}_icd.json"; \
        done > /etc/dpkg/dpkg.cfg.d/ferelix-mesa; \
    fi; \
    apt-get install -y --no-install-recommends \
    vainfo \
    mesa-va-drivers/trixie-backports mesa-libgallium/trixie-backports \
    libvulkan1 mesa-vulkan-drivers/trixie-backports \
    pciutils \
    curl \
    ca-certificates \
    openssl \
    gosu; \
    dpkg --compare-versions "$(dpkg-query -W -f='${Version}' mesa-va-drivers)" ge 26.1.6; \
    rm /etc/apt/sources.list.d/ferelix-mesa.list; \
    rm -rf /var/lib/apt/lists/*

# Use the matching Jellyfin ffmpeg and ffprobe, including their private libraries.
# Pin both release artifacts so an upstream change cannot silently alter playback.
ENV PATH="/usr/lib/jellyfin-ffmpeg:${PATH}"
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) sha=8e30f9f7f3958c524bec8334540e4241145ad4300b328a08a55783c619187225 ;; \
        arm64) sha=a8fa3ec7cf8fbaf06bb4fdb768d4dd7798277fe4c4b66884c777dc7d575877fb ;; \
        *) echo "Unsupported architecture: $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSL --retry 3 "https://repo.jellyfin.org/debian/pool/main/j/jellyfin-ffmpeg/jellyfin-ffmpeg7_7.1.4-3-trixie_${arch}.deb" -o /tmp/jellyfin.deb; \
    echo "$sha  /tmp/jellyfin.deb" | sha256sum -c -; \
    apt-get update; \
    apt-get install -y --no-install-recommends /tmp/jellyfin.deb; \
    ffmpeg -version | grep -q Jellyfin; \
    ffprobe -version | grep -q Jellyfin; \
    if [ "$arch" = amd64 ]; then ffmpeg -hide_banner -filters | grep -q tonemap_cuda; fi; \
    rm /tmp/jellyfin.deb; \
    rm -rf /var/lib/apt/lists/*

# Avoid experimental AMD encoder format conversion during VA-API/Vulkan interop.
ENV AMD_DEBUG=noefc

# Do not rely on the relative order of Debian's multiarch and local libraries.
COPY --from=sqlite-builder /libsqlite3.so.0 /opt/ferelix/sqlite/libsqlite3.so.0
ENV LD_LIBRARY_PATH=/opt/ferelix/sqlite
RUN python -c "import sqlite3; assert sqlite3.sqlite_version_info == (3, 55, 0), sqlite3.sqlite_version"

RUN useradd -m ferelix && mkdir -p /config && chown ferelix:ferelix /config
WORKDIR /app
COPY --from=python-builder /app/.venv ./.venv
ENV PATH="/app/.venv/bin:${PATH}"

# Alembic reads its configuration from pyproject.toml.
COPY server/pyproject.toml server/alembic.ini ./
COPY server/alembic/ ./alembic/
COPY server/app/ ./app/
RUN python -m compileall -q app alembic

# Copy frontend build from stage 1
COPY --from=frontend-builder /build/dist ./app/static
COPY clients/web/LICENSE ./app/static/GPL-3.0.txt
COPY server/LICENSE ./app/static/AGPL-3.0.txt

# Copy and set up entrypoint
COPY --chmod=755 docker/docker-entrypoint.sh /usr/local/bin/

# Expose port
EXPOSE 8000 8443 45821/udp

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f "http://localhost:${PORT:-8000}/health" || exit 1

# Set volumes
VOLUME /config

ARG FERELIX_REVISION
ARG FERELIX_REF
ARG FERELIX_REPOSITORY
ENV FERELIX_REVISION=${FERELIX_REVISION} FERELIX_REF=${FERELIX_REF} FERELIX_REPOSITORY=${FERELIX_REPOSITORY}

# Set default environment variables
ENV FERELIX_CONTAINER=1 \
    FERELIX_TLS_DIR=/config/tls \
    DATABASE_URL=sqlite+aiosqlite:////config/ferelix.db \
    FERELIX_GPU_CACHE=/config/gpu.json \
    FERELIX_THUMBNAIL_DIR=/config/thumbnails \
    FERELIX_METADATA_DIR=/config/metadata \
    PUID=1000 \
    PGID=1000

# Run entrypoint
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--workers", "1"]

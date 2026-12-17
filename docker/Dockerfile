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

# =============================================================================
# Stage 2: Build backend
# =============================================================================
FROM python:3.15.3-slim-trixie

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_SYSTEM_PYTHON=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_NO_CACHE=1

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    vainfo \
    mesa-va-drivers \
    pciutils \
    curl \
    ca-certificates \
    openssl \
    gosu \
    && rm -rf /var/lib/apt/lists/*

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

# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /uvx /bin/

# Create app user and directories
RUN useradd -m ferelix && \
    mkdir -p /app /config && \
    chown -R ferelix:ferelix /app /config

# Set working directory
WORKDIR /app

# Switch to ferelix user for installing dependencies
USER ferelix

# Copy and install dependencies
COPY --chown=ferelix:ferelix server/pyproject.toml server/uv.lock ./
RUN uv sync --locked --no-default-groups

# Copy application code
COPY --chown=ferelix:ferelix server/ ./

# Copy frontend build from stage 1
COPY --from=frontend-builder --chown=ferelix:ferelix /build/dist ./app/static

# Switch back to root for entrypoint setup
USER root

# Copy and set up entrypoint
COPY docker/docker-entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Set volumes
VOLUME /config

ARG FERELIX_REVISION
ARG FERELIX_REF
ARG FERELIX_REPOSITORY
ENV FERELIX_REVISION=${FERELIX_REVISION} FERELIX_REF=${FERELIX_REF} FERELIX_REPOSITORY=${FERELIX_REPOSITORY}

# Set default environment variables
ENV DATABASE_URL=sqlite+aiosqlite:////config/ferelix.db \
    FERELIX_GPU_CACHE=/config/gpu.json \
    FERELIX_THUMBNAIL_DIR=/config/thumbnails \
    FERELIX_METADATA_DIR=/config/metadata \
    PUID=1000 \
    PGID=1000

# Run entrypoint
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uv", "run", "--no-sync", "fastapi", "run", "--workers", "1"]

ARG BASE=debian:trixie-slim
FROM ${BASE}
RUN if command -v apt-get; then apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd systemd-sysv curl ca-certificates; else dnf -y install systemd; fi
ARG DESKTOP=false
RUN if [ "$DESKTOP" = true ]; then \
      if command -v apt-get; then DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends zenity xdg-utils; \
      else dnf -y install zenity xdg-utils; fi; \
    fi
CMD ["/sbin/init"]

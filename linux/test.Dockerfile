ARG BASE=debian:trixie-slim
FROM ${BASE}
RUN if command -v apt-get; then apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd systemd-sysv curl ca-certificates; else dnf -y install systemd; fi
CMD ["/sbin/init"]

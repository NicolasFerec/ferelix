ARG BASE=debian:trixie-slim
FROM ${BASE}
RUN if command -v apt-get; then apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd systemd-sysv curl ca-certificates; else dnf -y install systemd; fi
ARG DESKTOP=false
RUN if [ "$DESKTOP" = true ]; then \
      if command -v apt-get; then DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends zenity xdg-utils pkexec python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 dbus-x11 xvfb xauth; \
      else dnf -y install zenity xdg-utils polkit python3-gobject-base gtk3 libayatana-appindicator-gtk3 dbus-daemon xorg-x11-server-Xvfb xorg-x11-xauth; fi; \
    fi
CMD ["/sbin/init"]

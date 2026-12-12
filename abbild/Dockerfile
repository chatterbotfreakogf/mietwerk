# Mietwerk-Startpaket (13.12.2026): alles, was ein gemieteter Vast-Rechner zum Rendern braucht, fertig installiert.
# Dasselbe Grundabbild wie das frühere Modal-Abbild (`drehwerk.hf_image`): Debian bookworm, Node 22.23.5. Nur freie Software,
# keine Projektdaten (Puppen, Teile, Szenen kommen zur Laufzeit).
FROM node:22.23.5-bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    NVIDIA_DRIVER_CAPABILITIES=all \
    HYPERFRAMES_NO_TELEMETRY=1 \
    DO_NOT_TRACK=1 \
    CONTAINER=true \
    HYPERFRAMES_RENDER_LOCK=off

RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends ca-certificates openssh-server python3 python3-pil ffmpeg \
    libnss3 libdbus-1-3 libatk1.0-0 libgbm1 libasound2 libxrandr2 libxkbcommon0 libxfixes3 libxcomposite1 libxdamage1 \
    libatk-bridge2.0-0 libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libcups2 libdrm2 libxshmfence1 fonts-liberation \
    libegl1 libgl1 libgles2 libvulkan1 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /hf
COPY hf/ /hf/
RUN npm ci --no-audit --no-fund \
 && npx hyperframes browser ensure \
 && node bundeln.mjs \
 && touch /hf/.fertig

# Vast startet bei jeder Anmeldung tmux, solange diese Datei fehlt (gemessen 13.12.: Befehle kamen nicht durch)
RUN mkdir -p /root/.ssh /puppen /teile && touch /root/.no_auto_tmux

LABEL org.opencontainers.image.source="https://github.com/chatterbotfreakogf/mietwerk" \
      org.opencontainers.image.description="Mietwerk-Startpaket: HyperFrames 0.10.17, three 0.187.0, Chrome, ffmpeg (YouTube und Reels)"

FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /app

# Install Python, Node 20, Blender, and Playwright deps
RUN apt-get update && apt-get install -y \
    python3 python3-pip python3-venv \
    curl git xz-utils \
    libx11-6 libxi6 libxrender1 libxxf86vm1 libxfixes3 libgl1 libegl1 libxkbcommon0 libsm6 \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && apt-get install -y blender \
    && rm -rf /var/lib/apt/lists/*

COPY . /app

# Install gltf-transform CLI & Playwright globally for Agent 4
RUN npm install -g @gltf-transform/cli playwright && npx playwright install chromium

ENV OLI_BIBLIOTECA_DIR=/app/biblioteca/mobiliario_nexpo
ENV OLI_FILA_DIR=/app/expo_fila
ENV OLI_SITE_DIR="/app/Site OliDesing"
ENV OLI_DEMOS_DIR=/app/demos
ENV BLENDER_EXE=/usr/bin/blender
ENV PORT=7860

EXPOSE 7860

CMD ["python3", "/app/pipeline_3d/server.py"]

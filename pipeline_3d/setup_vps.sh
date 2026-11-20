#!/usr/bin/env bash
set -euo pipefail

echo "=== OliDesign 3D Autonomous Pipeline - Oracle Cloud Ubuntu Setup ==="
sudo apt-get update
sudo apt-get install -y python3 python3-pip blender curl git

# Node 20 + gltf-transform + Playwright
if ! command -v node &> /dev/null; then
  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
  sudo apt-get install -y nodejs
fi

sudo npm install -g @gltf-transform/cli playwright
npx playwright install chromium

echo "Setup concluido! Defina GEMINI_API_KEY, TRIPO_API_KEY e rode:"
echo "  python3 /app/pipeline_3d/orchestrator.py"

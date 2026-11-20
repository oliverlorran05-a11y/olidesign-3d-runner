---
title: OliDesign 3D Autonomous Pipeline
emoji: 🏗️
colorFrom: slate
colorTo: emerald
sdk: docker
app_port: 7860
pinned: false
---

# OliDesign 3D Autonomous Pipeline (Hugging Face Space)

Motor 3D autônomo com **Blender Headless + Abacus RouteLLM + TripoAI/Hi3D + Draco/WebGL**.

## Como subir em 3 passos (100% gratuito, sem cartão):
1. Crie um novo Space em `huggingface.co/new-space` escolhendo **Docker (Blank)** e hardware **CPU Basic (Free - 16 GB RAM)**.
2. Suba os arquivos de `OliDesign/` (`pipeline_3d/`, `biblioteca/mobiliario_nexpo/`, `expo_fila/`) — usando `pipeline_3d/Dockerfile` na raiz do Space e este `README.md`.
3. Em **Settings → Variables and secrets**, adicione suas chaves:
   - `ABACUS_API_KEY`
   - `TRIPO_API_KEY` (opcional)
   - `HI3D_ACCESS_KEY` / `HI3D_SECRET_KEY` (opcional)

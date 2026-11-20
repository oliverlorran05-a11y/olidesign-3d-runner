import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("OLI_BIBLIOTECA_DIR", str(ROOT / "biblioteca" / "mobiliario_nexpo"))
os.environ.setdefault("OLI_FILA_DIR", str(ROOT / "expo_fila"))
os.environ.setdefault("OLI_DEMOS_DIR", str(ROOT / "demos"))
os.environ.setdefault("BLENDER_EXE", os.environ.get("BLENDER_EXE", "/usr/bin/blender"))

sys.path.insert(0, str(ROOT / "pipeline_3d"))

from orchestrator import PipelineOrchestrator

if __name__ == "__main__":
    demand = os.environ.get("DEMAND", "").strip()
    reference_image = os.environ.get("REFERENCE_URL", "").strip()
    if not demand:
        raise SystemExit("DEMAND env var is required")

    orch = PipelineOrchestrator()
    res = orch.process_demand(
        demand,
        use_llm=True,
        render_views=True,
        reference_image=reference_image,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))

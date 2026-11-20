import json
import time
import urllib.request
from pathlib import Path
from typing import Optional
from config import TRIPO_API_KEY


class TripoHook:
    """Optional TripoAI 3D generator for bespoke client products (isolated objects only)."""

    API_BASE = "https://api.tripo3d.ai/v2/openapi"

    def generate_product_glb(self, name: str, prompt: str, out_path: Path) -> Optional[Path]:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if not TRIPO_API_KEY:
            # Offline/no-key mode: return None so SceneBuilder places a clean branded pedestal/placeholder
            return None

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {TRIPO_API_KEY}",
            "User-Agent": "OliDesign-Pipeline/1.0",
        }
        payload = json.dumps({"type": "text_to_model", "prompt": prompt}).encode("utf-8")
        req = urllib.request.Request(f"{self.API_BASE}/task", data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            task_data = json.loads(resp.read().decode("utf-8"))
        task_id = task_data["data"]["task_id"]

        # Poll up to 120s
        for _ in range(24):
            time.sleep(5)
            poll_req = urllib.request.Request(f"{self.API_BASE}/task/{task_id}", headers=headers)
            with urllib.request.urlopen(poll_req, timeout=20) as resp:
                status_data = json.loads(resp.read().decode("utf-8"))["data"]
            if status_data["status"] == "success":
                out = status_data.get("output", {})
                glb_url = out.get("pbr_model") or out.get("model") or out.get("base_model")
                if glb_url:
                    urllib.request.urlretrieve(glb_url, out_path)
                    return out_path
                return None
            if status_data["status"] in ("failed", "cancelled", "unknown"):
                return None
        return None

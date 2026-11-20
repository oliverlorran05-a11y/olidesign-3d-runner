import json
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from agents.intake_reader import StandBriefing
from config import DEMOS_PUBLIC_DIR, SITE_DIR


class PublisherAgent:
    """Agent 5: Compresses GLB, persists to HF Dataset + Firestore, and publishes to /demo & /presentation."""

    def publish(
        self,
        brief: StandBriefing,
        raw_glb_path: Path,
        ceo_score: float,
        validate_url: Optional[str] = None,
        renders: Optional[List[str]] = None,
    ) -> Dict:
        raw_glb = Path(raw_glb_path)
        if not raw_glb.exists():
            raise FileNotFoundError(f"GLB bruto nao encontrado: {raw_glb}")

        demo_dir = DEMOS_PUBLIC_DIR / brief.slug
        demo_dir.mkdir(parents=True, exist_ok=True)
        final_glb = demo_dir / "demo.glb"

        compressed = self._compress_glb(raw_glb, final_glb)

        saved_renders: List[str] = []
        for r_path in (renders or []):
            rp = Path(r_path)
            if rp.exists():
                dst_r = demo_dir / rp.name
                shutil.copy2(rp, dst_r)
                saved_renders.append(
                    f"https://huggingface.co/datasets/Oliverlou/olidesign-demos/resolve/main/{brief.slug}/{rp.name}"
                )

        meta = {
            "slug": brief.slug,
            "client_name": brief.client_name,
            "width_m": brief.width_m,
            "depth_m": brief.depth_m,
            "height_m": brief.height_m,
            "stand_type": brief.stand_type,
            "primary_color": brief.primary_color,
            "accent_color": brief.accent_color,
            "ceo_score": ceo_score,
            "compressed_draco": compressed,
            "disclaimer": brief.disclaimer,
            "renders": saved_renders,
            "created_at": datetime.now().isoformat(),
            "demo_url": f"https://olidesing-web.vercel.app/demo/{brief.slug}",
            "presentation_url": f"https://olidesing-web.vercel.app/presentation/{brief.slug}",
        }
        (demo_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        persisted = self._persist_to_hf_dataset(brief.slug, demo_dir)
        firestore_ok = self._register_in_firestore(brief, meta, saved_renders)

        webgl_ok = True
        webgl_errors = []
        if validate_url:
            webgl_ok, webgl_errors = self.validate_mobile_webgl(validate_url)

        return {
            "slug": brief.slug,
            "final_glb": str(final_glb),
            "size_kb": round(final_glb.stat().st_size / 1024, 1),
            "compressed": compressed,
            "persisted_dataset": persisted,
            "firestore_registered": firestore_ok,
            "demo_url": meta["demo_url"],
            "presentation_url": meta["presentation_url"],
            "webgl_ok": webgl_ok,
            "webgl_errors": webgl_errors,
        }

    def _persist_to_hf_dataset(self, slug: str, demo_dir: Path) -> bool:
        token = os.environ.get("HF_TOKEN", "").strip()
        if not token:
            return False
        try:
            from huggingface_hub import HfApi
            api = HfApi(token=token)
            api.upload_folder(
                folder_path=str(demo_dir),
                path_in_repo=slug,
                repo_id="Oliverlou/olidesign-demos",
                repo_type="dataset",
                commit_message=f"Publish persistent stand {slug}",
            )
            return True
        except Exception as e:
            print(f"[Publisher] HF dataset persist skipped: {e}")
            return False

    def _register_in_firestore(self, brief: StandBriefing, meta: Dict, renders: List[str]) -> bool:
        url = f"https://firestore.googleapis.com/v1/projects/olidesing-project-14924/databases/(default)/documents/stands/{brief.slug}"
        payload = {
            "fields": {
                "name": {"stringValue": brief.client_name.upper()},
                "slug": {"stringValue": brief.slug},
                "glbUrl": {"stringValue": f"https://olidesing-web.vercel.app/api/demo/{brief.slug}"},
                "logoUrl": {"stringValue": "/logos/logo.svg"},
                "isActive": {"booleanValue": True},
                "status": {"stringValue": "approved"},
                "ceoScore": {"doubleValue": float(meta["ceo_score"])},
                "renders": {"arrayValue": {"values": [{"stringValue": r} for r in renders]}},
                "updatedAt": {"stringValue": meta["created_at"]},
            }
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return 200 <= resp.status < 300
        except Exception as e:
            print(f"[Publisher] Firestore register skipped: {e}")
            return False

    def _compress_glb(self, src_glb: Path, dst_glb: Path) -> bool:
        import platform
        is_win = platform.system() == "Windows"
        bin_name = "gltf-transform.cmd" if is_win else "gltf-transform"
        gltf_cli = SITE_DIR / "node_modules" / ".bin" / bin_name
        # Try gltf-transform optimize (Draco mesh compression + WebP/KTX2 textures)
        cmd_candidates = [
            [str(gltf_cli), "optimize", str(src_glb), str(dst_glb), "--compress", "draco", "--texture-compress", "webp"],
            [str(gltf_cli), "draco", str(src_glb), str(dst_glb)],
        ]
        for cmd in cmd_candidates:
            if not Path(cmd[0]).exists():
                continue
            try:
                proc = subprocess.run(cmd, cwd=str(SITE_DIR), capture_output=True, text=True, errors="ignore", timeout=90, shell=is_win)
                if proc.returncode == 0 and dst_glb.exists() and dst_glb.stat().st_size > 1000:
                    return True
            except Exception:
                continue

        # Fallback: copy raw GLB cleanly so pipeline never blocks
        shutil.copy2(src_glb, dst_glb)
        return False

    def validate_mobile_webgl(self, url: str) -> tuple[bool, list]:
        """Opens /demo/[slug] in headless Chromium mobile (390x844) and checks for WebGL/console errors."""
        script = f"""
import {{ chromium }} from 'playwright';
const browser = await chromium.launch();
const page = await browser.newPage({{ viewport: {{ width: 390, height: 844 }} }});
const errors = [];
page.on('pageerror', e => errors.push(e.message));
page.on('console', m => {{ if (m.type() === 'error') errors.push(m.text()); }});
await page.goto('{url}', {{ waitUntil: 'networkidle', timeout: 30000 }});
await page.waitForSelector('canvas', {{ timeout: 15000 }});
const box = await page.locator('canvas').first().boundingBox();
await browser.close();
console.log(JSON.stringify({{ ok: !!box && box.width > 100 && errors.length === 0, errors }}));
"""
        try:
            proc = subprocess.run(["node", "-e", script], cwd=str(SITE_DIR), capture_output=True, text=True, errors="ignore", timeout=45)
            if proc.returncode == 0 and proc.stdout.strip():
                res = json.loads(proc.stdout.strip().splitlines()[-1])
                return res.get("ok", False), res.get("errors", [])
        except Exception as e:
            return False, [str(e)]
        return False, ["Playwright validation failed"]

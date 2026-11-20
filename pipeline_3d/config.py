import os
import platform
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent

# Load .env automatically if present
ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.exists():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

# Portable paths: works on Windows local (G:\Meu Drive\OliDesign) and Linux Oracle VPS
BIBLIOTECA_DIR = Path(os.getenv("OLI_BIBLIOTECA_DIR", PROJECT_ROOT / "biblioteca" / "mobiliario_nexpo"))
CATALOG_JSON = BIBLIOTECA_DIR / "catalogo.json"
EXPO_FILA_DIR = Path(os.getenv("OLI_FILA_DIR", PROJECT_ROOT / "expo_fila"))
SITE_DIR = Path(os.getenv("OLI_SITE_DIR", PROJECT_ROOT / "Site OliDesing"))
DEMOS_PUBLIC_DIR = Path(os.getenv("OLI_DEMOS_DIR", SITE_DIR / "public" / "demos"))

# Blender executable path
if platform.system() == "Windows":
    DEFAULT_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
else:
    DEFAULT_BLENDER = "/usr/bin/blender"

BLENDER_EXE = os.getenv("BLENDER_EXE", DEFAULT_BLENDER)

# Quality & Loop Limits
CEO_APPROVAL_THRESHOLD = 80.0
MAX_BUILD_ITERATIONS = 4

# API Keys
ABACUS_API_KEY = os.getenv("ABACUS_API_KEY", "")
ABACUS_BASE_URL = os.getenv("ABACUS_BASE_URL", "https://routellm.abacus.ai/v1")
ABACUS_MODEL = os.getenv("ABACUS_MODEL", "route-llm")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
TRIPO_API_KEY = os.getenv("TRIPO_API_KEY", "")
HI3D_ACCESS_KEY = os.getenv("HI3D_ACCESS_KEY", "")
HI3D_SECRET_KEY = os.getenv("HI3D_SECRET_KEY", "")

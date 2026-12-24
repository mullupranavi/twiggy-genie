"""All settings in one place. Values come from environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def _load_env_file() -> None:
    """Read a local .env file, if there is one. Real environment variables win."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env_file()


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///./twiggy.db").strip().strip("'\"")
    # Hosts hand out postgres:// or postgresql:// URLs. SQLAlchemy needs the driver name too.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DATABASE_URL = _database_url()
# Render sets RENDER_EXTERNAL_URL by itself.
PUBLIC_URL = (os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or "http://localhost:8000").rstrip("/")

# AI models, best first. Gemini and Groq both speak the same "OpenAI-style" API.
# If one is slow, busy or out of free quota, the next one takes over (see llm.py).
def _models(name: str, default: str) -> list[str]:
    return [m.strip() for m in (os.getenv(name) or default).split(",") if m.strip()]


LLM_PROVIDERS = [
    {"name": "gemini", "key": os.getenv("GEMINI_API_KEY", "").strip(), "model": model,
     "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"}
    for model in _models("GEMINI_MODEL", "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.6-flash")
] + [
    {"name": "groq", "key": os.getenv("GROQ_API_KEY", "").strip(), "model": model,
     "url": "https://api.groq.com/openai/v1/chat/completions"}
    for model in _models("GROQ_MODEL", "openai/gpt-oss-120b")
]

# Money rules
RECONFIRM_ABOVE = 2000          # rupees; above this we ask a second time
CONFIRMATION_TTL_SECONDS = 600  # a confirmation id dies after 10 minutes
MAX_QUANTITY = 50               # of one dish

# Login tokens
TOKEN_TTL_DAYS = 30

# Delivery time
ROAD_FACTOR = 1.3    # roads are longer than a straight line
SPEED_KMPH = 25      # average scooter speed in city traffic

# Order simulator (real seconds, so a demo moves quickly)
ACCEPT_AFTER = int(os.getenv("SIM_ACCEPT_AFTER", "20"))
PREPARE_AFTER = int(os.getenv("SIM_PREPARE_AFTER", "60"))
SECONDS_PER_MINUTE = float(os.getenv("SIM_SECONDS_PER_MINUTE", "3"))

"""Start FastAPI locally against Docker PostgreSQL (localhost:5433) using ../.env."""
import os
from pathlib import Path
import uvicorn

env_path = Path(__file__).resolve().parent.parent / ".env"
env_vars = {}
if env_path.is_file():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env_vars[k.strip()] = v.strip().strip('"').strip("'")

pw = env_vars.get("POSTGRES_PASSWORD", "change_me_now")
os.environ.setdefault(
    "DATABASE_URL",
    f"postgresql+psycopg://scheduler_admin:{pw}@localhost:5433/scheduler_db",
)
if "WEBHOOK_SECRET" in env_vars:
    os.environ.setdefault("WEBHOOK_SECRET", env_vars["WEBHOOK_SECRET"])

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=9090, reload=False)

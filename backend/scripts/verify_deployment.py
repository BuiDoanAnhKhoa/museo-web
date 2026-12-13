"""Pre-demo operational & security verification script (Section 3.8 & Section 7).

Run from backend/:
    python -m scripts.verify_deployment
"""
import json
import sys
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import make_engine
from app.models.catalog import Asset, Group, Topic
from app.services.navigation import CHECKPOINTS, compute_route
from app.services.rag.health import check_rag_index_integrity


def main() -> int:
    settings = get_settings()
    failures: list[str] = []
    report: dict = {}

    # 1. Database schema & catalog counts
    engine = make_engine(settings.database_url)
    try:
        with engine.connect() as conn:
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        with Session(engine) as db:
            groups = db.scalar(select(func.count()).select_from(Group)) or 0
            topics = db.scalar(select(func.count()).select_from(Topic)) or 0
            assets = db.scalar(select(func.count()).select_from(Asset)) or 0
        report["database"] = {"migration": rev, "groups": groups, "topics": topics, "assets": assets}
        if groups != 5 or topics != 38 or assets < 235:
            failures.append(f"Unexpected catalog counts: groups={groups}, topics={topics}, assets={assets}")
    except Exception as exc:
        failures.append(f"Database check failed: {exc}")
    finally:
        engine.dispose()

    # 2. RAG chunks & verified_embeddings SHA-256 integrity
    rag_health = check_rag_index_integrity(settings.dataset_dir)
    report["rag_index"] = rag_health
    if rag_health.get("status") != "ok" or not rag_health.get("hash_match"):
        failures.append(f"RAG index integrity failed: {rag_health}")

    # 3. Navigation checkpoint graph connectivity
    try:
        route = compute_route("CP01", "CP08")
        report["navigation"] = {
            "checkpoints": len(CHECKPOINTS),
            "sample_route_steps": len(route["steps"]),
            "mode": route["mode"],
        }
    except Exception as exc:
        failures.append(f"Navigation check failed: {exc}")

    # 4. Security check: ensure no .env file is committed inside repo root
    repo_root = Path(__file__).resolve().parents[2]
    env_file = repo_root / ".env"
    report["security"] = {
        "env_file_in_repo_root": env_file.exists(),
        "chat_rate_limit_per_minute": settings.chat_rate_limit_per_minute,
        "ai_timeout_seconds": settings.ai_timeout_seconds,
        "admin_api_enabled": bool(settings.admin_api_key),
        "gemini_configured": bool(settings.gemini_api_key),
        "dut_ai_configured": bool(settings.dut_ai_api_key),
    }

    report["ok"] = len(failures) == 0
    report["failures"] = failures
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())

"""Create a fresh local R5 browser fixture. Run with the backend Python environment."""

import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from uuid import UUID


BACKEND = Path(__file__).resolve().parents[1] / "backend"
TITLE = "仓储知识库项目（演练）"


def write_private_json(path, data):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
        out.write("\n")


def create_accounts():
    from app.db.session import SessionLocal
    from app.services.commercial_identity import bootstrap_identity

    actors = {}
    space_id = None
    with SessionLocal() as db:
        for role, display_name, persona in (
            ("owner", "演练主管", "product"), ("sales", "演练销售", "sales"),
            ("sa", "演练售前", "sa"), ("product", "演练产品", "product"),
            ("delivery", "演练交付", "delivery"), ("service", "演练服务", "service"),
        ):
            target = {"space_id": space_id} if space_id else {"space_name": "商业化工作台（演练）"}
            username = f"r5-browser-{role}"
            password = secrets.token_urlsafe(24)
            user, space = bootstrap_identity(db, username=username, password=password, name=display_name,
                                             persona=persona, **target)
            space_id = space.id
            actors[role] = {"username": username, "password": password, "user_id": str(user.id)}
    return str(space_id), actors


def create_opportunity(space_id, owner):
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as client:
        def post(path, payload):
            response = client.post(path, json=payload)
            if not response.is_success:
                raise RuntimeError(f"Fixture request failed: POST {path} ({response.status_code})")
            return response.json()

        login = post("/api/commercial/auth/login", {
            "username": owner["username"], "password": owner["password"],
        })
        client.headers.update({"Authorization": "Bearer " + login["access_token"]})
        url = "https://warehouse.example.invalid/notice"
        authorization = "local_synthetic_fixture"
        source = post("/api/intelligence/sources", {
            "space_id": space_id, "name": "合成仓储项目采购来源", "entry_url": url,
            "approved_domains": ["warehouse.example.invalid"], "authorization_ref": authorization,
            "kind": "procurement", "status": "active", "collection_method": "authorized_import",
            "idempotency_key": "warehouse-source",
        })
        imported = post(f"/api/intelligence/sources/{source['id']}/imports", {
            "url": url, "title": "演练仓储知识库采购公告", "body": "采购人：演练仓储公司。\n项目编号：R5-WH。\n需求：仓储知识库。",
            "authorization_ref": authorization, "idempotency_key": "warehouse-notice",
        })
        signal_id = imported["signals"][0]["id"]
        account = post("/api/commercial/accounts", {
            "space_id": space_id, "name": "演练仓储公司", "signal_ids": [signal_id],
            "idempotency_key": "warehouse-account",
        })
        opportunity = post("/api/commercial/opportunities", {
            "space_id": space_id, "account_id": account["id"], "signal_id": signal_id, "title": TITLE,
            "owner_id": owner["user_id"], "next_action": "核对样本字段", "reason": "仓储知识库演练采购公告",
            "idempotency_key": "warehouse-opportunity",
        })
        logout = client.post("/api/commercial/auth/logout")
        if not logout.is_success:
            raise RuntimeError(f"Fixture logout failed ({logout.status_code})")
    return {"opportunity_id": opportunity["id"], "account_id": account["id"], "signal_id": signal_id}


def provision(directory):
    if not directory.is_absolute():
        raise ValueError("--directory must be an absolute path")
    if "?" in str(directory.resolve()):
        raise ValueError("The SQLite database directory cannot contain a URL query delimiter (?)")
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or any(directory.iterdir()):
        raise ValueError("--directory must be a fresh, empty directory")
    directory = directory.resolve()
    database = directory / "team.sqlite"
    # Exclusive creation claims the directory for this run before any DB access.
    os.close(os.open(database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    database_url = f"sqlite:///{database}"
    os.environ.update(
        DATABASE_URL=database_url, COMMERCIAL_TEAM_MODE="true", WECHAT_AGENT_AUTO_START="false",
        RESEARCH_JOB_WORKER_ENABLED="false", PENDING_ITEM_RECOVERY_ENABLED="false",
    )
    sys.path.insert(0, str(BACKEND))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True, timeout=180)
    space_id, actors = create_accounts()
    owner = actors["owner"]
    objects = create_opportunity(space_id, owner)
    from app.db.session import SessionLocal
    from app.models.entities import KnowledgeEntry

    with SessionLocal() as db:
        entry = KnowledgeEntry(user_id=UUID(owner["user_id"]), title="演练专用旧版行动资料",
                               content="合成原件：回访前核对验收人。", is_focus_reference=True)
        db.add(entry)
        db.commit()
        objects["legacy_focus_id"] = str(entry.id)

    write_private_json(directory / "objects.json", objects)
    write_private_json(directory / "synthetic-access.json", {**owner, "space_id": space_id, "accounts": actors})
    print(f"Prepared six synthetic accounts and one opportunity in {directory}")
    print(f"DATABASE_URL={database_url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path, help="A new directory or existing empty directory")
    args = parser.parse_args()
    try:
        provision(args.directory)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Provisioning failed: {exc}\n")


if __name__ == "__main__":
    main()

"""Run offline V5 comparisons. Output only aggregate results and row indices."""

import argparse
import json
import os
import sqlite3
import sys
from decimal import InvalidOperation
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--organization", required=True, type=UUID)
    parser.add_argument("--plan", required=True, type=Path)
    commands = parser.add_subparsers(dest="kind", required=True)
    crm = commands.add_parser("crm")
    crm.add_argument("--snapshot", required=True, type=Path)
    crm.add_argument("--instance", required=True, type=UUID)
    commands.add_parser("roi")
    args = parser.parse_args()
    os.environ.update(
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    from app.services import commercial_v5_assurance as audit

    try:
        raw = args.plan.read_bytes()
        if args.kind == "crm":
            result = audit.compare_crm(
                args.snapshot,
                audit.CRM.model_validate_json(raw),
                args.organization,
                args.instance,
            )
        else:
            result = audit.organization_roi(
                audit.OrganizationStudy.model_validate_json(raw), args.organization
            )
    except ValidationError as exc:
        print(json.dumps({"error": "invalid_fields", "count": exc.error_count()}))
        return 2
    except ValueError as exc:
        code = str(exc)
        print(
            json.dumps(
                {
                    "error": code
                    if code.isidentifier() and code.isascii()
                    else "invalid_input"
                }
            )
        )
        return 2
    except (
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        OSError,
        sqlite3.Error,
        InvalidOperation,
        HTTPException,
    ):
        print(json.dumps({"error": "invalid_or_inconsistent_snapshot"}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(bool(result.get("issues")))


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from app.copywriting import (
    COPYWRITING_GATES,
    validate_copywriting_rubric,
)
from app.database import SessionLocal
from app.models import AuditLog, RubricCriterion, RubricVersion, Tenant, User
from app.subroles import SHARED_SUBROLE, SUBROLE_KEYS
from app.schemas import RubricCriterionInput, criterion_evidence_anchors


def _load_rubric_data(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Rubric file not found: {path}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError("Rubric file must be UTF-8 JSON") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc

    if isinstance(data, dict):
        if "rubrics" in data:
            data = data["rubrics"]
        else:
            data = [data]
    if not isinstance(data, list) or not data:
        raise ValueError("Rubric JSON must contain an object or a non-empty rubrics array")
    if not all(isinstance(item, dict) for item in data):
        raise ValueError("Every rubric entry must be a JSON object")
    return data


def _normalize_int_anchor_keys(anchors: dict[str, Any]) -> dict[int, str]:
    normalized: dict[int, str] = {}
    for key, value in anchors.items():
        try:
            anchor_key = int(key)
        except (TypeError, ValueError) as exc:
            raise ValueError("Scoring anchor keys must be integers from 0 through 5") from exc
        if anchor_key not in range(6):
            raise ValueError("Scoring anchor keys must be integers from 0 through 5")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Scoring anchor text cannot be empty")
        normalized[anchor_key] = value
    return normalized


def import_rubric_data(
    db,
    *,
    rubrics: list[dict[str, Any]],
    tenant_id: int,
    actor_user_id: int | None = None,
) -> list[RubricVersion]:
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if tenant is None:
        raise ValueError(f"Tenant not found: tenant_id={tenant_id}")

    actor = db.query(User).filter(User.id == actor_user_id).first() if actor_user_id is not None else None
    if actor_user_id is not None and actor is None:
        raise ValueError(f"Actor user not found: user_id={actor_user_id}")

    imported: list[RubricVersion] = []
    for data in rubrics:
        evaluation_type = data.get("evaluation_type", "general")
        version = data.get("version")
        work_type = data.get("work_type", "text")
        subrole = data.get("subrole", "all" if evaluation_type == "general" else "copywriter")
        criteria = data.get("criteria")

        if not isinstance(version, str) or not version.strip():
            raise ValueError("Each rubric requires a non-empty version")
        if work_type not in {"text", "image"}:
            raise ValueError(f"Unsupported work_type for rubric {version}: {work_type}")
        if evaluation_type not in {"general", "copywriting"}:
            raise ValueError(f"Unsupported evaluation_type for rubric {version}: {evaluation_type}")
        if subrole not in {*SUBROLE_KEYS, SHARED_SUBROLE}:
            raise ValueError(f"Unsupported subrole for rubric {version}: {subrole}")
        if evaluation_type == "copywriting" and (work_type != "text" or subrole != "copywriter"):
            raise ValueError("Copywriting rubrics must use work_type=text and subrole=copywriter")
        if not isinstance(criteria, list) or not 1 <= len(criteria) <= 12:
            raise ValueError(f"Rubric {version} must contain between 1 and 12 criteria")

        duplicate = db.query(RubricVersion).filter(
            RubricVersion.tenant_id == tenant_id,
            RubricVersion.version == version,
            RubricVersion.work_type == work_type,
            RubricVersion.subrole == subrole,
            RubricVersion.evaluation_type == evaluation_type,
        ).first()
        if duplicate is not None:
            raise ValueError(
                f"Rubric version already exists: {version} ({work_type}/{subrole}/{evaluation_type})"
            )

        rubric_criteria: list[RubricCriterion] = []
        if evaluation_type == "general":
            seen_keys: set[str] = set()
            for item in criteria:
                if not isinstance(item, dict):
                    raise ValueError(f"Rubric {version} criteria must be objects")
                key = item.get("key")
                name = item.get("name")
                guidance = item.get("guidance")
                if not isinstance(key, str) or len(key) < 2 or key in seen_keys:
                    raise ValueError(f"Rubric {version} contains a missing or duplicate criterion key")
                if not isinstance(name, str) or not name or not isinstance(guidance, str) or not guidance:
                    raise ValueError(f"Rubric {version} criterion {key} requires name and guidance")
                seen_keys.add(key)
                rubric_criteria.append(RubricCriterion(
                    criterion_key=key,
                    name=name,
                    guidance=guidance,
                    weight=0,
                    scoring_anchors=criterion_evidence_anchors(RubricCriterionInput.model_validate({
                        "key": key, "name": name, "guidance": guidance,
                        "evidence_requirements": item.get("evidence_requirements", []),
                    }).evidence_requirements) if "evidence_requirements" in item else {},
                ))
            passing_threshold = 80
            mandatory_gates = {}
        else:
            for item in criteria:
                if not isinstance(item, dict):
                    raise ValueError(f"Rubric {version} criteria must be objects")
                anchors = item.get("scoring_anchors")
                if not isinstance(anchors, dict):
                    raise ValueError(f"Rubric {version} criterion {item.get('key')} requires scoring_anchors")
                item["scoring_anchors"] = _normalize_int_anchor_keys(anchors)
            passing_threshold = data.get("passing_threshold", 80)
            mandatory_gates = data.get("mandatory_gates", dict(COPYWRITING_GATES))
            if not isinstance(passing_threshold, int) or isinstance(passing_threshold, bool):
                raise ValueError(f"Rubric {version} passing_threshold must be an integer")
            if not isinstance(mandatory_gates, dict):
                raise ValueError(f"Rubric {version} mandatory_gates must be an object")

            seen_keys: set[str] = set()
            for item in criteria:
                key = item.get("key")
                name = item.get("name")
                guidance = item.get("guidance")
                weight = item.get("weight")
                anchors = item.get("scoring_anchors")
                if not isinstance(key, str) or len(key) < 2 or key in seen_keys:
                    raise ValueError(f"Rubric {version} contains a missing or duplicate criterion key")
                if not isinstance(name, str) or not name or not isinstance(guidance, str) or not guidance:
                    raise ValueError(f"Rubric {version} criterion {key} requires name and guidance")
                if not isinstance(weight, int) or isinstance(weight, bool):
                    raise ValueError(f"Rubric {version} criterion {key} weight must be an integer")
                seen_keys.add(key)
                rubric_criteria.append(RubricCriterion(
                    criterion_key=key,
                    name=name,
                    guidance=guidance,
                    weight=weight,
                    scoring_anchors=anchors,
                ))

            try:
                validate_copywriting_rubric(rubric_criteria, passing_threshold, mandatory_gates)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid copywriting rubric {version}: {exc}") from exc

        db.query(RubricVersion).filter(
            RubricVersion.tenant_id == tenant_id,
            RubricVersion.work_type == work_type,
            RubricVersion.subrole == subrole,
            RubricVersion.evaluation_type == evaluation_type,
            RubricVersion.is_active.is_(True),
        ).update({RubricVersion.is_active: False}, synchronize_session=False)

        rubric = RubricVersion(
            tenant_id=tenant_id,
            version=version,
            work_type=work_type,
            subrole=subrole,
            evaluation_type=evaluation_type,
            passing_threshold=passing_threshold,
            mandatory_gates=mandatory_gates,
            is_active=True,
            created_by_user_id=actor_user_id,
            criteria=rubric_criteria,
        )
        db.add(rubric)
        db.flush()
        db.add(AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.id if actor else None,
            actor_role="system",
            action="rubric_imported",
            resource_type="rubric_version",
            resource_id=str(rubric.id),
            outcome="success",
            details_json={
                "version": rubric.version,
                "work_type": rubric.work_type,
                "subrole": rubric.subrole,
                "evaluation_type": rubric.evaluation_type,
                "criterion_count": len(rubric.criteria),
                "provisioning_method": "local_cli",
            },
        ))
        imported.append(rubric)

    db.commit()
    return imported


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import rubric versions directly into the configured local/backend database."
    )
    parser.add_argument("--file", required=True, type=Path, help="UTF-8 JSON rubric file")
    parser.add_argument("--tenant-id", type=int, help="Target tenant ID")
    parser.add_argument("--tenant-slug", help="Target tenant slug")
    parser.add_argument("--actor-user-id", type=int, help="Optional existing local user ID for audit attribution")
    args = parser.parse_args()

    if (args.tenant_id is None) == (args.tenant_slug is None):
        print("Specify exactly one of --tenant-id or --tenant-slug.", file=sys.stderr)
        return 2

    try:
        rubrics = _load_rubric_data(args.file)
        with SessionLocal() as db:
            if args.tenant_slug:
                tenant = db.query(Tenant).filter(Tenant.slug == args.tenant_slug).first()
                if tenant is None:
                    raise ValueError(f"Tenant not found: slug={args.tenant_slug}")
                tenant_id = tenant.id
            else:
                tenant_id = args.tenant_id
            imported = import_rubric_data(
                db,
                rubrics=rubrics,
                tenant_id=tenant_id,
                actor_user_id=args.actor_user_id,
            )
            summaries = [
                f"{item.version} ({item.work_type}/{item.subrole}/{item.evaluation_type})"
                for item in imported
            ]
    except ValueError as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1

    print(
        "Imported "
        f"{len(imported)} rubric version(s): "
        + ", ".join(summaries)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

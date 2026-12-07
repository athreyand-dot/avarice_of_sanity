"""Normalize feedback without copying source text or treating behavior as evidence."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import update
from sqlalchemy.orm import Session, load_only

from app.audit import create_audit_log
from app.department_authorization import authorize_reference_document
from app.learning_models import FeedbackEvent, LearningPolicy
from app.models import (
    Department, DepartmentMembership, EvaluationEvent, EvaluationManagerReview, Membership, Product,
    ReferenceDocument, ReferenceProduct,
    RubricVersion, Submission, TaskDefinition, TaskDefinitionVersion, TaskVersionRole, User,
    WorkflowDiscoveryPolicy, utc_now,
)
from app.workflow_evidence import WORK, evidence_fingerprint, source_query


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PolicyInput(StrictInput):
    expected_revision: int = Field(ge=0)
    enabled: bool
    notice_version: str = Field(pattern=r"^[a-zA-Z0-9._-]{1,40}$")
    notice_delivered: bool
    retention_days: int = Field(ge=1, le=365)
    minimum_cases: int = Field(ge=2, le=25)
    minimum_holdout: int = Field(ge=2, le=25)


class FeedbackInput(StrictInput):
    submission_id: int = Field(gt=0)
    revision_id: int | None = Field(default=None, gt=0)
    kind: Literal[
        "reference_useful", "reference_irrelevant", "employee_correction", "manager_correction",
        "evaluation_result", "revision", "guidance_accepted", "guidance_rejected", "verified_outcome",
        "clarification_reused", "workflow_correction", "guidance_preference", "retrieval_query_improved",
    ]
    evaluation_id: int | None = Field(default=None, gt=0)
    manager_review_id: int | None = Field(default=None, gt=0)
    reference_id: int | None = Field(default=None, gt=0)
    reference_version: int | None = Field(default=None, gt=0)
    guidance_event_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,99}$")
    finding_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    clarification_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:@-]{1,100}$")
    workflow_variant_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:@-]{1,100}$")
    query_fingerprint: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    preference_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:@-]{1,100}$")
    adaptation_scope: Literal["tenant", "department", "role", "task", "brand", "product", "individual"] | None = None
    adaptation_scope_id: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def paired_evidence(self):
        has_reference = self.reference_id is not None and self.reference_version is not None
        if (self.reference_id is None) != (self.reference_version is None):
            raise ValueError("A reference requires its exact version")
        if (self.kind in {"reference_useful", "reference_irrelevant"}) != has_reference:
            raise ValueError("Supply a reference only for reference feedback")
        if self.kind in {"manager_correction", "verified_outcome"} and self.manager_review_id is None:
            raise ValueError("An exact manager review is required")
        if (self.manager_review_id is not None or self.kind in {
            "evaluation_result", "guidance_accepted", "guidance_rejected",
        }) and self.evaluation_id is None:
            raise ValueError("An exact evaluation is required")
        if self.kind == "revision" and self.revision_id is None:
            raise ValueError("An exact revision is required")
        if self.kind == "clarification_reused" and self.clarification_id is None:
            raise ValueError("A clarification identity is required")
        if self.kind == "workflow_correction" and self.workflow_variant_id is None:
            raise ValueError("A workflow variant identity is required")
        if self.kind == "retrieval_query_improved" and self.query_fingerprint is None:
            raise ValueError("A retrieval query fingerprint is required")
        if self.kind == "guidance_preference" and self.preference_key is None:
            raise ValueError("A guidance preference key is required")
        if self.adaptation_scope == "individual" and self.adaptation_scope_id is None:
            raise ValueError("Individual adaptation requires an exact subject identity")
        return self


@dataclass(frozen=True)
class LearningActor:
    user: User
    tenant_id: int


def session_cache(db: Session) -> dict:
    return db.info.setdefault("phase8_request_cache", {})


def clear_session_cache(db: Session) -> None:
    db.info.pop("phase8_request_cache", None)


def cached_user(db: Session, user_id: int) -> User | None:
    cache = session_cache(db)
    key = ("user", user_id)
    if key not in cache:
        cache[key] = db.get(User, user_id, populate_existing=True)
    return cache[key]


def preload_users(db: Session, tenant_id: int, user_ids: set[int]) -> None:
    cache = session_cache(db)
    missing_users = {uid for uid in user_ids if ("user", uid) not in cache}
    if missing_users:
        loaded = {
            user.id: user
            for user in db.query(User).filter(User.id.in_(missing_users)).populate_existing().all()
        }
        for uid in missing_users:
            cache[("user", uid)] = loaded.get(uid)
    missing_members = {uid for uid in user_ids if ("member", tenant_id, uid) not in cache}
    if missing_members:
        loaded_members = {
            row.user_id: row
            for row in db.query(Membership).join(User, User.id == Membership.user_id).filter(
                Membership.tenant_id == tenant_id,
                Membership.user_id.in_(missing_members),
                User.is_active.is_(True),
            ).populate_existing().all()
        }
        for uid in missing_members:
            cache[("member", tenant_id, uid)] = loaded_members.get(uid)
    missing_depts = {uid for uid in user_ids if ("departments", tenant_id, uid) not in cache}
    if missing_depts:
        dept_map: dict[int, list[int]] = {uid: [] for uid in missing_depts}
        rows = db.query(
            DepartmentMembership.user_id, DepartmentMembership.department_id,
        ).join(
            Department,
            (Department.tenant_id == DepartmentMembership.tenant_id)
            & (Department.id == DepartmentMembership.department_id),
        ).filter(
            DepartmentMembership.tenant_id == tenant_id,
            DepartmentMembership.user_id.in_(missing_depts),
            DepartmentMembership.is_active.is_(True),
            Department.is_active.is_(True),
        ).all()
        for uid, dept_id in rows:
            if len(dept_map[uid]) < 2:
                dept_map[uid].append(dept_id)
        for uid, dept_ids in dept_map.items():
            cache[("departments", tenant_id, uid)] = dept_ids


def member(db: Session, tenant_id: int, user_id: int) -> Membership | None:
    cache = session_cache(db)
    key = ("member", tenant_id, user_id)
    if key not in cache:
        cache[key] = db.query(Membership).join(User, User.id == Membership.user_id).filter(
            Membership.tenant_id == tenant_id, Membership.user_id == user_id, User.is_active.is_(True),
        ).populate_existing().first()
    return cache[key]


def is_admin(db: Session, tenant_id: int, user_id: int) -> bool:
    membership = member(db, tenant_id, user_id)
    return bool(membership and membership.role in {"admin", "mekanic"})


def departments(db: Session, tenant_id: int, user_id: int, department_id: int | None = None) -> list[int]:
    cache = session_cache(db)
    key = ("departments", tenant_id, user_id)
    if key not in cache:
        query = db.query(DepartmentMembership.department_id).join(
            Department, (Department.tenant_id == DepartmentMembership.tenant_id)
            & (Department.id == DepartmentMembership.department_id),
        ).filter(
            DepartmentMembership.tenant_id == tenant_id, DepartmentMembership.user_id == user_id,
            DepartmentMembership.is_active.is_(True), Department.is_active.is_(True),
        )
        cache[key] = [identifier for (identifier,) in query.limit(2).all()]
    department_ids = cache[key]
    if department_id is not None:
        return [identifier for identifier in department_ids if identifier == department_id]
    return list(department_ids)


def require_admin(db: Session, actor: LearningActor) -> None:
    if not is_admin(db, actor.tenant_id, actor.user.id):
        raise HTTPException(403, "Tenant learning administration requires a local administrator")


def audit(db: Session, actor: LearningActor, action: str, details: dict) -> None:
    from app.models import Tenant

    create_audit_log(
        db, actor_user=actor.user, tenant=db.get(Tenant, actor.tenant_id), action=f"learning_{action}",
        resource_type="learning", resource_id=None, outcome="recorded", details=details, commit=False,
    )


def policies(db: Session, tenant_id: int, *, lock: bool = False):
    if lock:
        # Keep the lock order consistent with discovery revocation and restore.
        for table, version in ((WorkflowDiscoveryPolicy, WorkflowDiscoveryPolicy.version),
                               (LearningPolicy, LearningPolicy.revision)):
            db.execute(update(table).where(table.tenant_id == tenant_id).values({version: version}))
    cache = session_cache(db)
    cache_key = ("policies", tenant_id)
    if not lock and cache_key in cache:
        return cache[cache_key]
    policy = db.get(LearningPolicy, tenant_id, populate_existing=True)
    discovery = db.get(WorkflowDiscoveryPolicy, tenant_id, populate_existing=True)
    settings = {**discovery.settings_json, "policy_revision": discovery.version} if discovery else {}
    result = policy, settings
    if not lock:
        cache[cache_key] = result
    return result


def active_policy(db: Session, tenant_id: int, *, lock: bool = False):
    policy, settings = policies(db, tenant_id, lock=lock)
    if not policy or not policy.enabled or not all(
        settings.get(key) for key in ("enabled", "submitted_work_enabled", "notice_delivered", "retention_days")
    ):
        raise HTTPException(403, "Feedback processing is disabled for this tenant")
    return policy, settings


def policy_view(policy: LearningPolicy | None) -> dict:
    if policy is None:
        return {"revision": 0, "enabled": False}
    return {key: getattr(policy, key) for key in (
        "revision", "enabled", "notice_version", "retention_days", "minimum_cases", "minimum_holdout",
    )}


def configure_policy(db: Session, actor: LearningActor, payload: PolicyInput) -> dict:
    from app.models import Tenant

    clear_session_cache(db)
    require_admin(db, actor)
    # The tenant row also serializes the first configuration, before a policy row exists.
    db.execute(update(Tenant).where(Tenant.id == actor.tenant_id).values(id=Tenant.id))
    policy, settings = policies(db, actor.tenant_id, lock=True)
    if payload.expected_revision != (policy.revision if policy else 0):
        raise HTTPException(409, "Learning policy changed")
    if payload.enabled and (
        not payload.notice_delivered or not settings.get("submitted_work_enabled")
        or not settings.get("enabled") or not settings.get("notice_delivered")
        or payload.retention_days > (settings.get("retention_days") or 0)
    ):
        raise HTTPException(422, "Learning requires delivered notice and an eligible submitted-work policy")
    if policy is None:
        policy = LearningPolicy(tenant_id=actor.tenant_id, revision=0)
        db.add(policy)
    for key, value in payload.model_dump(exclude={"expected_revision", "notice_delivered"}).items():
        setattr(policy, key, value)
    policy.revision += 1
    result = policy_view(policy)
    audit(db, actor, "policy_changed", {"revision": policy.revision, "enabled": policy.enabled})
    db.commit()
    return result


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def preload_references(db: Session, tenant_id: int, reference_ids: set[int]) -> None:
    cache = session_cache(db)
    missing_refs = {rid for rid in reference_ids if ("ref_doc", tenant_id, rid) not in cache}
    if missing_refs:
        docs = db.query(ReferenceDocument).options(load_only(
            ReferenceDocument.id, ReferenceDocument.tenant_id, ReferenceDocument.department_id,
            ReferenceDocument.brand, ReferenceDocument.task_type, ReferenceDocument.permission_revision,
            ReferenceDocument.subrole, ReferenceDocument.version, ReferenceDocument.approval_status,
        )).filter(
            ReferenceDocument.tenant_id == tenant_id, ReferenceDocument.id.in_(missing_refs),
        ).populate_existing().all()
        by_id = {doc.id: doc for doc in docs}
        for rid in missing_refs:
            cache[("ref_doc", tenant_id, rid)] = by_id.get(rid)
    missing_prods = {rid for rid in reference_ids if ("ref_products", tenant_id, rid) not in cache}
    if missing_prods:
        prod_map: dict[int, set[int]] = {rid: set() for rid in missing_prods}
        for ref_id, prod_id in db.query(ReferenceProduct.reference_id, ReferenceProduct.product_id).filter(
            ReferenceProduct.tenant_id == tenant_id, ReferenceProduct.reference_id.in_(missing_prods),
        ).all():
            prod_map[ref_id].add(prod_id)
        for rid, pids in prod_map.items():
            cache[("ref_products", tenant_id, rid)] = pids


def cached_reference(db: Session, tenant_id: int, reference_id: int) -> ReferenceDocument | None:
    cache = session_cache(db)
    key = ("ref_doc", tenant_id, reference_id)
    if key not in cache:
        preload_references(db, tenant_id, {reference_id})
    return cache[key]


def cached_reference_products(db: Session, tenant_id: int, reference_id: int) -> set[int]:
    cache = session_cache(db)
    key = ("ref_products", tenant_id, reference_id)
    if key not in cache:
        preload_references(db, tenant_id, {reference_id})
    return cache[key]


def preload_source_contexts(
    db: Session, tenant_id: int, settings: dict, days: int, pairs: list[tuple[int, int | None]],
) -> None:
    cache = session_cache(db)
    employees = tuple(settings.get("employee_ids", []))
    notice_ver = settings.get("notice_version")
    policy_rev = settings.get("policy_revision")
    missing = [
        (sub_id, rev_id)
        for sub_id, rev_id in set(pairs)
        if ("source_context", tenant_id, sub_id, rev_id, employees, days, notice_ver, policy_rev) not in cache
    ]
    if not missing:
        return
    sub_ids = {sub_id for sub_id, _ in missing}
    query, _ = source_query(
        db, tenant_id, WORK, list(employees),
        utc_now() - timedelta(days=min(days, settings.get("retention_days") or 0)),
    )
    sources = {row.id: row for row in query.filter(Submission.id.in_(sub_ids)).all()}
    task_keys = {
        (row.task_definition_id, row.task_version_id, row.performing_role_id)
        for row in sources.values()
        if row.task_allowed and row.role_allowed and row.task_definition_id and row.task_version_id and row.performing_role_id
    }
    tasks_by_key: dict[tuple[str, int, str], tuple[str, list | None]] = {}
    if task_keys:
        task_ids = {k[0] for k in task_keys}
        ver_ids = {k[1] for k in task_keys}
        role_ids = {k[2] for k in task_keys}
        for row in db.query(
            TaskDefinition.id.label("task_id"),
            TaskDefinition.key.label("task_key"),
            TaskDefinitionVersion.id.label("version_id"),
            TaskDefinitionVersion.input_schema_json,
            TaskVersionRole.professional_role_id.label("role_id"),
        ).join(
            TaskDefinitionVersion, TaskDefinitionVersion.task_definition_id == TaskDefinition.id,
        ).join(
            TaskVersionRole, TaskVersionRole.task_version_id == TaskDefinitionVersion.id,
        ).filter(
            TaskDefinition.id.in_(task_ids), TaskDefinition.tenant_id == tenant_id,
            TaskDefinition.is_active.is_(True), TaskDefinitionVersion.id.in_(ver_ids),
            TaskDefinitionVersion.is_current.is_(True), TaskDefinitionVersion.is_published.is_(True),
            TaskVersionRole.professional_role_id.in_(role_ids),
        ).all():
            tasks_by_key[(row.task_id, row.version_id, row.role_id)] = (row.task_key, row.input_schema_json)
    valid_sub_ids = {
        row.id for row in sources.values()
        if (row.task_definition_id, row.task_version_id, row.performing_role_id) in tasks_by_key
    }
    sub_details = {}
    if valid_sub_ids:
        sub_details = {
            row.id: row
            for row in db.query(
                Submission.id, Submission.user_id, Submission.task_inputs_json, Submission.metadata_json,
            ).filter(Submission.tenant_id == tenant_id, Submission.id.in_(valid_sub_ids)).all()
        }
        preload_users(db, tenant_id, {row.user_id for row in sub_details.values()})
    raw_products: set[int] = set()
    extracted: dict[int, tuple[int, object, object, str, dict]] = {}
    for sub_id, rev_id in missing:
        cache_key = ("source_context", tenant_id, sub_id, rev_id, employees, days, notice_ver, policy_rev)
        source = sources.get(sub_id)
        if source is None or source.revision_id != rev_id or not source.task_allowed or not source.role_allowed:
            cache[cache_key] = None
            continue
        task_info = tasks_by_key.get((source.task_definition_id, source.task_version_id, source.performing_role_id))
        detail = sub_details.get(sub_id)
        if task_info is None or detail is None:
            cache[cache_key] = None
            continue
        task_key, input_schema = task_info
        owner = member(db, tenant_id, detail.user_id)
        if owner is None or source.performing_role_id not in (owner.subroles or []):
            cache[cache_key] = None
            continue
        owner_departments = departments(db, tenant_id, detail.user_id)
        if len(owner_departments) > 1:
            cache[cache_key] = None
            continue
        fields = {
            item["type"]: item["key"] for item in input_schema or []
            if isinstance(item, dict) and item.get("type") in {"brand", "product"} and isinstance(item.get("key"), str)
        }
        inputs_json = detail.task_inputs_json or {}
        meta_json = detail.metadata_json or {}
        brand_val = inputs_json.get(fields["brand"]) if "brand" in fields else meta_json.get("brand")
        prod_val = inputs_json.get(fields["product"]) if "product" in fields else meta_json.get("product_id")
        if isinstance(prod_val, str) and prod_val.isascii() and prod_val.isdecimal() and len(prod_val) <= 10:
            prod_val = int(prod_val)
        if type(prod_val) is int and 0 < prod_val <= 2147483647:
            raw_products.add(prod_val)
        scope = {
            "task_id": source.task_definition_id, "task_version_id": source.task_version_id,
            "role_id": source.performing_role_id, "modality": source.modality,
            "department_id": owner_departments[0] if owner_departments else None, "brand": None, "product_id": None,
        }
        extracted[sub_id] = (detail.user_id, brand_val, prod_val, task_key, scope)
    missing_prod_cache = {pid for pid in raw_products if ("product_brand", tenant_id, pid) not in cache}
    if missing_prod_cache:
        prod_rows = {
            pid: brand
            for pid, brand in db.query(Product.id, Product.brand).filter(
                Product.tenant_id == tenant_id, Product.id.in_(missing_prod_cache),
            ).all()
        }
        for pid in missing_prod_cache:
            cache[("product_brand", tenant_id, pid)] = prod_rows.get(pid)
    for sub_id, rev_id in missing:
        cache_key = ("source_context", tenant_id, sub_id, rev_id, employees, days, notice_ver, policy_rev)
        if cache_key in cache:
            continue
        uid, brand_val, prod_val, task_key, scope = extracted[sub_id]
        if not bind_product(db, tenant_id, scope, brand_val, prod_val):
            cache[cache_key] = None
        else:
            cache[cache_key] = (uid, scope, task_key)


def source_context(db: Session, tenant_id: int, settings: dict, days: int, payload: FeedbackInput):
    cache = session_cache(db)
    cache_key = (
        "source_context", tenant_id, payload.submission_id, payload.revision_id,
        tuple(settings.get("employee_ids", [])), days,
        settings.get("notice_version"), settings.get("policy_revision"),
    )
    if cache_key not in cache:
        preload_source_contexts(db, tenant_id, settings, days, [(payload.submission_id, payload.revision_id)])
    val = cache[cache_key]
    if val is None:
        return None
    uid, scope, task_key = val
    return uid, dict(scope), task_key


def bind_product(db, tenant_id, scope, brand, product):
    if isinstance(brand, str) and (len(brand) > 120 or any(ord(character) < 32 for character in brand)):
        return False
    brand = brand.casefold() if isinstance(brand, str) and brand else None
    if brand and scope["brand"] not in {None, brand}:
        return False
    scope["brand"] = brand or scope["brand"]
    if product is None:
        return True
    if isinstance(product, str) and product.isascii() and product.isdecimal() and len(product) <= 10:
        product = int(product)
    if type(product) is not int or not 0 < product <= 2147483647 or scope["product_id"] not in {None, product}:
        return False
    cache = session_cache(db)
    prod_key = ("product_brand", tenant_id, product)
    if prod_key not in cache:
        cache[prod_key] = db.query(Product.brand).filter_by(id=product, tenant_id=tenant_id).scalar()
    stored_brand = cache[prod_key]
    if not stored_brand or (scope["brand"] and stored_brand.casefold() != scope["brand"]):
        return False
    scope.update(product_id=product, brand=stored_brand.casefold())
    return True


def reference_access(db: Session, tenant_id: int, user: User, reference: ReferenceDocument, role: str) -> bool:
    cache = session_cache(db)
    key = (
        "reference_access", tenant_id, user.id, reference.id, reference.version,
        reference.permission_revision, role,
    )
    if key not in cache:
        cache[key] = reference.subrole in {"all", role} and authorize_reference_document(
            db, user=user, tenant_id=tenant_id, document=reference, requested_subrole=role, operation="retrieve",
        ).allowed
    return cache[key]


def resolve_feedback(db: Session, tenant_id: int, actor: User, policy, settings, payload: FeedbackInput) -> dict | None:
    source = source_context(db, tenant_id, settings, policy.retention_days, payload)
    membership = member(db, tenant_id, actor.id)
    if source is None or membership is None:
        return None
    owner_id, scope, task_key = source
    admin = membership.role in {"admin", "mekanic"}
    if scope["department_id"] is not None and actor.id != owner_id and scope["department_id"] not in departments(
        db, tenant_id, actor.id, scope["department_id"],
    ):
        return None
    if not admin and (
        owner_id != actor.id or scope["role_id"] not in (membership.subroles or [])
        or payload.kind in {"manager_correction", "verified_outcome"}
    ):
        return None
    proof = {
        "scope": scope, "actor_authority": "reviewer" if admin else "employee",
        "notice_version": policy.notice_version, "work_notice_version": settings.get("notice_version"),
        "policy_revision": policy.revision, "work_policy_revision": settings.get("policy_revision"),
    }
    if payload.evaluation_id is not None:
        evaluation = db.query(
            EvaluationEvent.rubric_version_id, EvaluationEvent.subrole,
            EvaluationEvent.evaluation_context_snapshot, EvaluationEvent.task_snapshot,
        ).join(RubricVersion, RubricVersion.id == EvaluationEvent.rubric_version_id).filter(
            EvaluationEvent.id == payload.evaluation_id, EvaluationEvent.tenant_id == tenant_id,
            EvaluationEvent.submission_id == payload.submission_id, EvaluationEvent.revision_id == payload.revision_id,
            EvaluationEvent.user_id == owner_id, RubricVersion.is_active.is_(True), RubricVersion.tenant_id == tenant_id,
        ).first()
        if evaluation is None or evaluation.subrole not in {"all", scope["role_id"]}:
            return None
        snapshot = evaluation.task_snapshot or {}
        if (
            snapshot.get("task_definition_id") != scope["task_id"]
            or snapshot.get("task_version_id") != scope["task_version_id"]
            or snapshot.get("performing_role_id") != scope["role_id"]
        ):
            return None
        proof["rubric_version_id"] = evaluation.rubric_version_id
        context = (evaluation.evaluation_context_snapshot or {}).get("brand_context") or {}
        if not bind_product(db, tenant_id, scope, context.get("brand"), context.get("product_id")):
            return None
    if payload.manager_review_id is not None:
        review = db.query(EvaluationManagerReview.review_json).filter_by(
            id=payload.manager_review_id, tenant_id=tenant_id, evaluation_event_id=payload.evaluation_id,
            reviewer_user_id=actor.id,
        ).scalar()
        if not review or not admin or owner_id == actor.id:
            return None
        if payload.kind == "manager_correction" and not (review.get("feedback_corrections") or review.get("score_overrides")):
            return None
        if payload.kind == "manager_correction":
            proof["corrected_criteria"] = sorted({
                correction["criterion_key"]
                for correction in review.get("feedback_corrections", []) + review.get("score_overrides", [])
                if isinstance(correction, dict) and isinstance(correction.get("criterion_key"), str)
            })
        if payload.kind == "verified_outcome" and review.get("final_approval_status") != "approved":
            return None
    if payload.reference_id is not None:
        reference = cached_reference(db, tenant_id, payload.reference_id)
        if (
            reference is None or reference.version != payload.reference_version
            or reference.approval_status != "approved"
            or not reference_access(db, tenant_id, actor, reference, scope["role_id"])
        ):
            return None
        if actor.id != owner_id:
            owner = cached_user(db, owner_id)
            if owner is None or not reference_access(db, tenant_id, owner, reference, scope["role_id"]):
                return None
        if reference.brand not in {None, "", "*"} and reference.brand.casefold() != scope["brand"]:
            return None
        if reference.task_type not in {None, "", task_key}:
            return None
        products = cached_reference_products(db, tenant_id, reference.id)
        if products and scope["product_id"] not in products:
            return None
        proof["permission_revision"] = reference.permission_revision
    if payload.adaptation_scope is not None:
        scope["adaptation_scope"] = payload.adaptation_scope
        if payload.adaptation_scope_id is not None:
            scope["adaptation_scope_id"] = payload.adaptation_scope_id
    return proof


def event_inputs(row: FeedbackEvent) -> FeedbackInput:
    return FeedbackInput(
        submission_id=row.submission_id, revision_id=row.revision_id, kind=row.kind,
        evaluation_id=row.evaluation_id, manager_review_id=row.manager_review_id,
        **row.provenance.get("reference", {}),
        **row.provenance.get("adapter", {}),
    )


def current_event(db: Session, row: FeedbackEvent, policy, settings) -> bool:
    cache = session_cache(db)
    key = (
        "current_event", row.tenant_id, row.id, row.fingerprint, policy.revision,
        settings.get("policy_revision"), policy.retention_days,
    )
    if key not in cache:
        if aware(row.created_at) <= utc_now() - timedelta(days=policy.retention_days):
            cache[key] = False
        else:
            actor = cached_user(db, row.actor_id)
            current = resolve_feedback(db, row.tenant_id, actor, policy, settings, event_inputs(row)) if actor else None
            cache[key] = current is not None and current == row.provenance["evidence"]
    return cache[key]


def record_feedback(db: Session, actor: LearningActor, payload: FeedbackInput) -> dict:
    clear_session_cache(db)
    tenant_id = actor.tenant_id
    policy, settings = active_policy(db, tenant_id, lock=True)
    proof = resolve_feedback(db, tenant_id, actor.user, policy, settings, payload)
    if proof is None:
        raise HTTPException(404, "Current authorized feedback evidence is unavailable")
    if payload.adaptation_scope == "department" and proof["scope"]["department_id"] is None:
        raise HTTPException(422, "Department adaptation requires authoritative departmental attribution")
    if payload.adaptation_scope == "individual" and (
        payload.adaptation_scope_id != str(actor.user.id)
    ):
        raise HTTPException(403, "Individual adaptation must resolve to the authenticated actor")
    if payload.adaptation_scope in {"brand", "product", "task", "role"}:
        key = {"brand": "brand", "product": "product_id", "task": "task_id", "role": "role_id"}[
            payload.adaptation_scope
        ]
        if payload.adaptation_scope_id is not None and str(proof["scope"][key]) != payload.adaptation_scope_id:
            raise HTTPException(403, "Adaptation scope does not match exact server-resolved evidence")
    fingerprint = evidence_fingerprint([actor.user.id, payload.model_dump(), proof])
    prior = db.query(FeedbackEvent).filter_by(tenant_id=tenant_id, fingerprint=fingerprint).first()
    if prior is not None:
        return {"id": prior.id, "reused": True, "provider_invocations": 0}
    row = FeedbackEvent(
        id=str(uuid4()), tenant_id=tenant_id, actor_id=actor.user.id, submission_id=payload.submission_id,
        revision_id=payload.revision_id, evaluation_id=payload.evaluation_id,
        manager_review_id=payload.manager_review_id, kind=payload.kind,
        scope_key=evidence_fingerprint(proof["scope"]), fingerprint=fingerprint,
        provenance={
            "evidence": proof,
            "reference": {
                "reference_id": payload.reference_id, "reference_version": payload.reference_version,
            } if payload.reference_id is not None else {},
            "adapter": {
                key: getattr(payload, key)
                for key in (
                    "guidance_event_id", "finding_id", "clarification_id", "workflow_variant_id",
                    "query_fingerprint", "preference_key", "adaptation_scope", "adaptation_scope_id",
                )
                if getattr(payload, key) is not None
            },
        },
    )
    db.add(row)
    audit(db, actor, "feedback_recorded", {"fingerprint": fingerprint, "kind": row.kind})
    db.commit()
    return {"id": row.id, "reused": False, "provider_invocations": 0}

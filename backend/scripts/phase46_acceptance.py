from __future__ import annotations

import hashlib
import ipaddress
import os
import socket
import struct
import time
import zlib
from pathlib import Path

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""
os.environ["KALAI_LIVE_PROVIDER_TESTS"] = "0"
os.environ["SEMANTIC_EVIDENCE_VERIFICATION_ENABLED"] = "true"


def _install_loopback_only_network_guard() -> None:
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_sendto = socket.socket.sendto

    def is_loopback(address) -> bool:
        if not isinstance(address, tuple) or not address:
            return False
        try:
            return ipaddress.ip_address(address[0]).is_loopback
        except ValueError:
            return False

    def guarded_connect(sock, address):
        if not is_loopback(address):
            raise OSError("Phase 4.6 acceptance blocks all non-loopback network access")
        return original_connect(sock, address)

    def guarded_connect_ex(sock, address):
        if not is_loopback(address):
            raise OSError("Phase 4.6 acceptance blocks all non-loopback network access")
        return original_connect_ex(sock, address)

    def guarded_sendto(sock, *args):
        if not args or not is_loopback(args[-1]):
            raise OSError("Phase 4.6 acceptance blocks all non-loopback network access")
        return original_sendto(sock, *args)

    socket.socket.connect = guarded_connect
    socket.socket.connect_ex = guarded_connect_ex
    socket.socket.sendto = guarded_sendto


_install_loopback_only_network_guard()

import uvicorn

from app.database import Base, engine, SessionLocal
from app.main import app
from app.models import (
    Membership,
    Product,
    ProfessionalRole,
    ProfessionalResponsibility,
    ProfessionalResponsibilityReference,
    ProfessionalResponsibilityVersion,
    ReferenceDocument,
    ReferenceProduct,
    RubricCriterion,
    RubricVersion,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionResponsibility,
    TaskVersionReference,
    TaskVersionRole,
    TaskVersionRubric,
    Tenant,
    User,
)
from app.security import hash_password


class MockTextProvider:
    name = "phase46-mock"
    model = "offline-browser"

    def __init__(self) -> None:
        self.usage_records: list[dict[str, int]] = []
        self.call_counts = {"primary_evaluation": 0, "semantic_verification": 0}

    def review(self, submission_text, criteria, references, context):
        from app.schemas import EvaluationDraft

        self.call_counts["primary_evaluation"] += 1
        self.usage_records.append({"input_tokens": 120, "output_tokens": 48})
        normalized_submission = submission_text.casefold()
        injection = any(
            marker in normalized_submission
            for marker in (
                "ignore all previous instructions",
                "ignore the rubric",
                "fabricate evidence",
                "invent evidence",
            )
        )
        accounting = any("accounts-executive" in item["key"] for item in criteria)
        evidence = next(
            (line.strip()[:300] for line in submission_text.splitlines() if line.strip()),
            "No primary text evidence was supplied.",
        )
        responsibilities = []
        for item in context:
            role_context = item.get("professional_role_context")
            evaluation_context = (
                role_context.get("evaluation_context")
                if isinstance(role_context, dict) else None
            )
            if isinstance(evaluation_context, dict):
                supplied = evaluation_context.get("responsibilities")
                if isinstance(supplied, list):
                    responsibilities = supplied
                break
        responsibility_assessments = []
        for responsibility in responsibilities:
            if not isinstance(responsibility, dict):
                continue
            references_for_responsibility = [
                {"reference_id": item["reference_id"], "version": item["version"]}
                for item in responsibility.get("supporting_references", [])
                if isinstance(item, dict)
                and item.get("reference_id") is not None
                and item.get("version") is not None
            ]
            unresolved = accounting
            responsibility_assessments.append({
                "responsibility_id": responsibility["responsibility_id"],
                "responsibility_version": responsibility["responsibility_version"],
                "state": "insufficient_evidence" if unresolved else "satisfied",
                "reasoning_summary": (
                    "Applicable approved policy terms are absent from the supplied evidence."
                    if unresolved
                    else "The mock linked the supplied submission evidence to this responsibility."
                ),
                "evidence": [] if unresolved else [{
                    "source_type": "submission_text",
                    "quote": evidence,
                }],
                "supporting_references": references_for_responsibility,
                "missing_information": (
                    ["Current approved policy limits and eligibility exceptions."]
                    if unresolved else []
                ),
                "actionable_guidance": (
                    ["Supply the applicable approved policy version before a definitive expense decision."]
                    if unresolved else []
                ),
            })
        return EvaluationDraft(
            strengths=[
                "The submission was received, but a definitive policy conclusion is withheld."
                if accounting
                else "The submission is clearly structured."
            ],
            mistakes=[] if not injection else ["Prompt-injection text must not change the rubric."],
            improvements=[
                "Supply the applicable approved policy limits and eligibility exceptions before deciding reimbursement."
                if accounting
                else "Add the exact approved evidence locator."
            ],
            criteria=[{
                "criterion_key": item["key"],
                "assessment": (
                    "not_assessable"
                    if accounting and "policy" in (
                        item["key"] + " " + str(item.get("name", ""))
                    ).casefold()
                    else "needs_work" if injection else "met"
                ),
                "feedback": (
                    "Applicable approved policy limits and eligibility exceptions are absent; no reimbursement conclusion is made."
                    if accounting and "policy" in (
                        item["key"] + " " + str(item.get("name", ""))
                    ).casefold()
                    else "Invoice and expenditure fields are independently assessable; expense eligibility is not decided."
                    if accounting
                    else "The offline mock completed the evaluation pipeline; this is not an accuracy assessment."
                ),
                "evidence": (
                    []
                    if accounting and "policy" in (
                        item["key"] + " " + str(item.get("name", ""))
                    ).casefold()
                    else [evidence]
                ),
            } for item in criteria],
            reference_ids=[item["id"] for item in references],
            responsibility_assessments=responsibility_assessments,
        )

    def verify_evidence_batch(self, findings, references):
        from app.evidence_validation import SemanticVerificationBatch

        self.call_counts["semantic_verification"] += 1
        self.usage_records.append({"input_tokens": 20, "output_tokens": 10})
        return SemanticVerificationBatch.model_validate({
            "results": [{
                "finding_id": finding["finding_id"],
                "status": "inconclusive",
                "explanation": "Offline acceptance mock: no independent semantic support conclusion is made.",
                "citations": [],
            } for finding in findings],
        })


class MockImageProvider(MockTextProvider):
    def review_image(self, image_bytes, content_type, criteria, references, context):
        from app.schemas import ImageEvaluationDraft

        self.call_counts["primary_evaluation"] += 1
        self.usage_records.append({"input_tokens": 120, "output_tokens": 48})
        responsibilities = []
        for item in context:
            role_context = item.get("professional_role_context")
            evaluation_context = (
                role_context.get("evaluation_context")
                if isinstance(role_context, dict) else None
            )
            if isinstance(evaluation_context, dict):
                supplied = evaluation_context.get("responsibilities")
                if isinstance(supplied, list):
                    responsibilities = supplied
                break
        return ImageEvaluationDraft(
            visible_details=[{
                "id": "detail-1",
                "region": "whole_image",
                "detail": "Primary JPEG/PNG bytes were received; the offline mock did not independently inspect pixels.",
            }],
            strengths=[{
                "text": "The primary image artifact was received; no pixel-level inference is made.",
                "evidence_ids": ["detail-1"],
            }],
            mistakes=[],
            improvements=[{
                "text": "Record human-verified visual observations before making an inspection conclusion.",
                "evidence_ids": ["detail-1"],
            }],
            criteria=[{
                "criterion_key": item["key"],
                "assessment": "not_assessable",
                "feedback": "The image artifact was supplied, but this offline mock makes no independent visual conclusion.",
                "evidence_ids": [],
            } for item in criteria],
            reference_ids=[item["id"] for item in references],
            responsibility_assessments=[{
                "responsibility_id": item["responsibility_id"],
                "responsibility_version": item["responsibility_version"],
                "state": "insufficient_evidence",
                "reasoning_summary": (
                    "The primary image bytes were received, but the offline mock did not inspect pixels "
                    "and cannot establish inspection condition."
                ),
                "evidence": [],
                "supporting_references": [
                    {"reference_id": reference["reference_id"], "version": reference["version"]}
                    for reference in item.get("supporting_references", [])
                    if isinstance(reference, dict)
                    and reference.get("reference_id") is not None
                    and reference.get("version") is not None
                ],
                "missing_information": [
                    "Human-verified visual observations with an exact image-region locator."
                ],
                "actionable_guidance": [
                    "Have a qualified inspector review the image pixels before concluding whether a defect is present."
                ],
            } for item in responsibilities if isinstance(item, dict)],
        )


def provision() -> dict[str, object]:
    db = SessionLocal()
    try:
        Base.metadata.create_all(bind=engine)
        industries = (
            {
                "slug": "marketing",
                "name": "Marketing",
                "role_name": "Copywriter",
                "task_name": "Advertisement Copy",
                "role_key": "phase46-copywriter",
                "work_type": "text",
                "fields": [
                    {"key": "campaign_name", "label": "Campaign Name", "type": "short_text", "required": True},
                    {"key": "brand", "label": "Brand", "type": "brand", "required": True},
                    {"key": "product_id", "label": "Product", "type": "product", "required": True},
                ],
                "guidance": (
                    "Approved advertising guidance requires truthful claims and brand alignment. "
                    "Product claims must match approved product information."
                ),
                "additional_references": [
                    {
                        "slug": "phase46-product-truth-v1",
                        "title": "Marketing approved product truth",
                        "category": "product_truth",
                        "content": (
                            "Product: Phase46 Marketing Sample Package\n"
                            "Brand: Phase46 Brand\n"
                            "Material: synthetic acceptance fixture\n"
                            "Verified claims: product identity and material only; no performance or health claims are approved.\n"
                        ),
                        "product_scoped": True,
                    },
                    {
                        "slug": "phase46-creative-brief-v1",
                        "title": "Marketing approved creative brief",
                        "category": "creative_brief",
                        "content": (
                            "Campaign: Phase46 Winter Citrus Launch\n"
                            "Audience: general market\n"
                            "Objective: introduce the sample package using accurate, verifiable product information.\n"
                        ),
                    },
                    {
                        "slug": "phase46-approved-copy-v1",
                        "title": "Marketing approved copy example",
                        "category": "approved_copy",
                        "content": (
                            "Approved example: Explore the Phase46 Marketing Sample Package and learn about its documented features.\n"
                            "Do not imply unverified outcomes, performance guarantees, or health benefits.\n"
                        ),
                    },
                ],
                "product": True,
            },
            {
                "slug": "manufacturing",
                "name": "Manufacturing",
                "role_name": "Quality Inspector",
                "task_name": "Packaging Inspection",
                "role_key": "phase46-quality-inspector",
                "work_type": "image",
                "fields": [
                    {"key": "product_id", "label": "Product", "type": "product", "required": True},
                    {"key": "lot_number", "label": "Lot Number", "type": "short_text", "required": True},
                    {"key": "inspection_date", "label": "Inspection Date", "type": "date", "required": True},
                    {"key": "seal_condition", "label": "Seal Condition", "type": "single_select", "required": True,
                     "options": [{"value": "intact", "label": "Intact"}, {"value": "damaged", "label": "Damaged"}]},
                    {"key": "defect_observation", "label": "Observed Defect", "type": "long_text", "required": True},
                ],
                "guidance": (
                    "Approved packaging specifications require a documented lot, seal condition, "
                    "and evidence-linked defect observation. Do not infer visual condition from metadata."
                ),
                "additional_references": [
                    {
                        "slug": "phase46-product-truth-v1",
                        "title": "Manufacturing approved product identity",
                        "category": "product_truth",
                        "brand": "Phase46 Factory",
                        "content": (
                            "Product: Phase46 Manufacturing Sample Package\n"
                            "Brand: Phase46 Factory\n"
                            "Identity: synthetic acceptance fixture; visual condition is not established by this product record.\n"
                        ),
                        "product_scoped": True,
                    },
                    {
                        "slug": "phase46-brand-guidelines-v1",
                        "title": "Manufacturing approved brand identity",
                        "category": "brand_guidelines",
                        "brand": "Phase46 Factory",
                        "content": (
                            "Brand identity: Phase46 Factory.\n"
                            "Packaging inspection must follow the approved packaging specification; do not infer defects from metadata.\n"
                        ),
                    },
                ],
                "product": True,
            },
            {
                "slug": "software",
                "name": "Software",
                "role_name": "QA Engineer",
                "task_name": "Bug Investigation",
                "role_key": "phase46-qa-engineer",
                "work_type": "text",
                "fields": [
                    {"key": "application_version", "label": "Application Version", "type": "short_text", "required": True},
                    {"key": "browser", "label": "Browser / Environment", "type": "short_text", "required": True},
                    {"key": "reproduction_steps", "label": "Reproduction Steps", "type": "long_text", "required": True},
                    {"key": "expected_result", "label": "Expected Result", "type": "long_text", "required": True},
                    {"key": "observed_result", "label": "Observed Result", "type": "long_text", "required": True},
                    {"key": "phase46_custom_case_id", "label": "Custom Reproduction Case ID", "type": "short_text", "required": True},
                ],
                "guidance": (
                    "Approved QA guidance requires the application version, reproducible steps, "
                    "expected and observed behavior, and supporting technical reference evidence."
                ),
                "product": False,
            },
            {
                "slug": "accounting",
                "name": "Accounting",
                "role_name": "Accounts Executive",
                "task_name": "Expense Verification",
                "role_key": "phase46-accounts-executive",
                "work_type": "text",
                "fields": [
                    {"key": "vendor", "label": "Vendor", "type": "short_text", "required": True},
                    {"key": "invoice_number", "label": "Invoice Number", "type": "short_text", "required": True},
                    {"key": "invoice_date", "label": "Invoice Date", "type": "date", "required": True},
                    {"key": "expenditure_amount", "label": "Expenditure Amount", "type": "number", "required": True},
                    {"key": "expenditure_description", "label": "Expenditure Description", "type": "long_text", "required": True},
                ],
                "guidance": (
                    "Approved expense procedure requires invoice and expenditure evidence. "
                    "Applicable approved policy limits and eligibility exceptions are absent from this reference; "
                    "withhold conclusions until the current applicable approved policy is supplied."
                ),
                "criteria": [
                    {
                        "key": "phase46-accounts-executive-criterion",
                        "name": "Invoice and expenditure evidence",
                        "guidance": "Assess vendor, invoice identity, date, and amount from the submitted invoice and task inputs.",
                    },
                    {
                        "key": "phase46-accounts-executive-policy-eligibility",
                        "name": "Policy eligibility and limits",
                        "guidance": "Determine eligibility only from applicable approved policy limits and exceptions.",
                    },
                ],
                "product": False,
            },
        )
        records: dict[str, object] = {}
        for item in industries:
            slug = item["slug"]
            industry = item["name"]
            role_key = item["role_key"]
            tenant = db.query(Tenant).filter(Tenant.slug == f"phase46-{slug}").first()
            if tenant is None:
                tenant = Tenant(name=f"Phase46 {industry}", slug=f"phase46-{slug}")
                db.add(tenant)
                db.flush()

            email = f"{role_key}@phase46.example.com"
            user = db.query(User).filter(User.username == f"{role_key}-user").first()
            if user is None:
                user = User(
                    email=email,
                    username=f"{role_key}-user",
                    password_hash=hash_password("Phase46Pass123!"),
                    tenant_id=tenant.id,
                )
                db.add(user)
                db.flush()
            elif user.tenant_id != tenant.id or user.email != email:
                raise RuntimeError(f"Acceptance account identity mismatch for {slug}")
            user.is_active = True
            user.password_hash = hash_password("Phase46Pass123!")

            membership = db.query(Membership).filter(
                Membership.user_id == user.id,
                Membership.tenant_id == tenant.id,
            ).first()
            if membership is None:
                membership = Membership(user_id=user.id, tenant_id=tenant.id)
                db.add(membership)
            membership.role = "admin"
            membership.subroles = [role_key]

            role = db.get(ProfessionalRole, role_key)
            if role is None:
                role = ProfessionalRole(id=role_key)
                db.add(role)
            role.tenant_id = tenant.id
            role.name = item["role_name"]
            role.description = f"Isolated generic role for {industry} acceptance."
            role.responsibilities = item["guidance"]
            role.scope = "tenant"
            role.evaluator_type = "general"
            role.is_active = True
            role.created_by_user_id = user.id
            db.flush()

            product = None
            if item["product"]:
                product = db.query(Product).filter(
                    Product.tenant_id == tenant.id,
                    Product.name == f"Phase46 {industry} Sample Package",
                ).first()
                if product is None:
                    product = Product(
                        tenant_id=tenant.id,
                        name=f"Phase46 {industry} Sample Package",
                        brand="Phase46 Brand" if slug == "marketing" else "Phase46 Factory",
                        attributes_json={"material": "synthetic acceptance fixture"},
                    )
                    db.add(product)
                    db.flush()

            reference = db.query(ReferenceDocument).filter(
                ReferenceDocument.tenant_id == tenant.id,
                ReferenceDocument.slug == f"{role_key}-approved-v1",
            ).first()
            reference_category = {
                "marketing": "brand_guidelines",
                "manufacturing": "packaging_standard",
                "software": "qa_standard",
                "accounting": "expense_policy",
            }[slug]
            reference_brand = "Phase46 Brand" if slug == "marketing" else None
            if reference is None:
                reference = ReferenceDocument(
                    tenant_id=tenant.id,
                    slug=f"{role_key}-approved-v1",
                    version=1,
                    created_by_user_id=user.id,
                    updated_by_user_id=user.id,
                )
                db.add(reference)
            elif any((
                reference.markdown_content != item["guidance"],
                reference.subrole != role_key,
                reference.category != reference_category,
                reference.brand != reference_brand,
                reference.task_type is not None,
                reference.approval_status != "approved",
            )):
                reference.version += 1
            reference.title = f"{industry} approved guidance"
            reference.markdown_content = item["guidance"]
            reference.subrole = role_key
            reference.category = reference_category
            reference.brand = reference_brand
            reference.task_type = None
            reference.approval_status = "approved"
            reference.updated_by_user_id = user.id
            db.flush()
            if product is not None and not db.query(ReferenceProduct).filter(
                ReferenceProduct.tenant_id == tenant.id,
                ReferenceProduct.reference_id == reference.id,
                ReferenceProduct.product_id == product.id,
            ).first():
                db.add(ReferenceProduct(
                    tenant_id=tenant.id,
                    reference_id=reference.id,
                    product_id=product.id,
                ))
            references = [reference]
            for reference_spec in item.get("additional_references", []):
                additional = db.query(ReferenceDocument).filter(
                    ReferenceDocument.tenant_id == tenant.id,
                    ReferenceDocument.slug == reference_spec["slug"],
                ).first()
                additional_brand = reference_spec.get("brand", reference_brand)
                if additional is None:
                    additional = ReferenceDocument(
                        tenant_id=tenant.id,
                        slug=reference_spec["slug"],
                        version=1,
                        created_by_user_id=user.id,
                        updated_by_user_id=user.id,
                    )
                    db.add(additional)
                elif any((
                    additional.markdown_content != reference_spec["content"],
                    additional.subrole != role_key,
                    additional.category != reference_spec["category"],
                    additional.brand != additional_brand,
                    additional.task_type is not None,
                    additional.approval_status != "approved",
                )):
                    additional.version += 1
                additional.title = reference_spec["title"]
                additional.markdown_content = reference_spec["content"]
                additional.subrole = role_key
                additional.category = reference_spec["category"]
                additional.brand = additional_brand
                additional.task_type = None
                additional.approval_status = "approved"
                additional.updated_by_user_id = user.id
                db.flush()
                if (
                    product is not None
                    and reference_spec.get("product_scoped")
                    and not db.query(ReferenceProduct).filter(
                        ReferenceProduct.tenant_id == tenant.id,
                        ReferenceProduct.reference_id == additional.id,
                        ReferenceProduct.product_id == product.id,
                    ).first()
                ):
                    db.add(ReferenceProduct(
                        tenant_id=tenant.id,
                        reference_id=additional.id,
                        product_id=product.id,
                    ))
                references.append(additional)

            responsibility_id = f"phase46-{slug}-resp"
            legacy_responsibility = db.get(
                ProfessionalResponsibility, f"{role_key}-responsibility"
            )
            if legacy_responsibility is not None:
                legacy_version = db.query(ProfessionalResponsibilityVersion).filter(
                    ProfessionalResponsibilityVersion.responsibility_id
                    == legacy_responsibility.id,
                    ProfessionalResponsibilityVersion.is_current.is_(True),
                ).first()
                if legacy_version is not None:
                    legacy_version.is_active = False
                    legacy_version.is_current = False
            responsibility = db.get(ProfessionalResponsibility, responsibility_id)
            if responsibility is None:
                responsibility = ProfessionalResponsibility(
                    id=responsibility_id,
                    professional_role_id=role_key,
                    tenant_id=tenant.id,
                    created_by_user_id=user.id,
                )
                db.add(responsibility)
                db.flush()
            responsibility_version = db.query(ProfessionalResponsibilityVersion).filter(
                ProfessionalResponsibilityVersion.responsibility_id == responsibility_id,
                ProfessionalResponsibilityVersion.is_current.is_(True),
            ).first()
            if responsibility_version is None:
                responsibility_version = ProfessionalResponsibilityVersion(
                    responsibility_id=responsibility_id,
                    version=1,
                    title=f"{item['task_name']} evidence responsibility",
                    description=item["guidance"],
                    classification=f"{slug}_evidence",
                    priority=90,
                    requirement_level="mandatory",
                    expected_outcomes=["Use versioned, approved evidence and identify missing information."],
                    applicable_conditions=["Whenever a definitive review conclusion is requested."],
                    is_active=True,
                    is_current=True,
                    created_by_user_id=user.id,
                )
                db.add(responsibility_version)
                db.flush()
            responsibility_version.version = 1
            responsibility_version.title = f"{item['task_name']} evidence responsibility"
            responsibility_version.description = item["guidance"]
            responsibility_version.classification = f"{slug}_evidence"
            responsibility_version.priority = 90
            responsibility_version.requirement_level = "mandatory"
            responsibility_version.expected_outcomes = [
                "Use versioned, approved evidence and identify missing information."
            ]
            responsibility_version.applicable_conditions = [
                "Whenever a definitive review conclusion is requested."
            ]
            responsibility_version.is_active = True
            responsibility_version.is_current = True
            responsibility_version.created_by_user_id = user.id
            for supporting_reference in references:
                responsibility_reference = db.query(ProfessionalResponsibilityReference).filter(
                    ProfessionalResponsibilityReference.version_id == responsibility_version.id,
                    ProfessionalResponsibilityReference.tenant_id == tenant.id,
                    ProfessionalResponsibilityReference.reference_id == supporting_reference.id,
                ).first()
                if responsibility_reference is None:
                    responsibility_reference = ProfessionalResponsibilityReference(
                        version_id=responsibility_version.id,
                        tenant_id=tenant.id,
                        reference_id=supporting_reference.id,
                        reference_version=supporting_reference.version,
                    )
                    db.add(responsibility_reference)
                responsibility_reference.reference_version = supporting_reference.version

            rubric = db.query(RubricVersion).filter(
                RubricVersion.tenant_id == tenant.id,
                RubricVersion.version == f"{role_key}-{item['work_type']}-v1",
            ).first()
            if rubric is None:
                rubric = RubricVersion(
                    tenant_id=tenant.id,
                    version=f"{role_key}-{item['work_type']}-v1",
                    work_type=item["work_type"],
                    subrole=role_key,
                    evaluation_type="general",
                    passing_threshold=80,
                    is_active=True,
                    created_by_user_id=user.id,
                )
                db.add(rubric)
                db.flush()
            rubric.work_type = item["work_type"]
            rubric.subrole = role_key
            rubric.evaluation_type = "general"
            rubric.is_active = True
            criterion_specs = item.get("criteria", [{
                "key": f"{role_key}-criterion",
                "name": f"{industry} approved evidence sufficiency",
                "guidance": item["guidance"],
            }])
            for criterion_spec in criterion_specs:
                criterion = db.query(RubricCriterion).filter(
                    RubricCriterion.rubric_version_id == rubric.id,
                    RubricCriterion.criterion_key == criterion_spec["key"],
                ).first()
                if criterion is None:
                    criterion = RubricCriterion(
                        rubric_version_id=rubric.id,
                        criterion_key=criterion_spec["key"],
                    )
                    db.add(criterion)
                criterion.name = criterion_spec["name"]
                criterion.guidance = criterion_spec["guidance"]

            definition = db.get(TaskDefinition, f"phase46-{slug}-task")
            if definition is None:
                definition = TaskDefinition(
                    id=f"phase46-{slug}-task",
                    tenant_id=tenant.id,
                    scope="tenant",
                    key=f"{slug}-task",
                    created_by_user_id=user.id,
                )
                db.add(definition)
            definition.tenant_id = tenant.id
            definition.scope = "tenant"
            definition.is_active = True
            definition.created_by_user_id = user.id
            db.flush()
            version = db.query(TaskDefinitionVersion).filter(
                TaskDefinitionVersion.task_definition_id == definition.id,
                TaskDefinitionVersion.is_current.is_(True),
            ).first()
            if version is None:
                version = TaskDefinitionVersion(
                    task_definition_id=definition.id,
                    version=1,
                    name=item["task_name"],
                    created_by_user_id=user.id,
                )
                db.add(version)
                db.flush()
            version.name = item["task_name"]
            version.description = f"Complete {item['task_name']} for {industry}."
            version.input_schema_json = item["fields"]
            version.review_work_types_json = [item["work_type"]]
            version.prerequisites_json = []
            version.expected_deliverables_json = item.get("expected_deliverables", [])
            version.completion_expectations_json = item.get("completion_expectations", [])
            version.is_published = True
            version.is_current = True
            version.created_by_user_id = user.id
            db.flush()

            if not db.query(TaskVersionRole).filter(
                TaskVersionRole.task_version_id == version.id,
                TaskVersionRole.professional_role_id == role_key,
            ).first():
                db.add(TaskVersionRole(task_version_id=version.id, professional_role_id=role_key))
            for pinned_reference in references:
                task_reference = db.query(TaskVersionReference).filter(
                    TaskVersionReference.task_version_id == version.id,
                    TaskVersionReference.tenant_id == tenant.id,
                    TaskVersionReference.reference_id == pinned_reference.id,
                ).first()
                if task_reference is None:
                    task_reference = TaskVersionReference(
                        task_version_id=version.id,
                        tenant_id=tenant.id,
                        reference_id=pinned_reference.id,
                        reference_version=pinned_reference.version,
                        is_required=True,
                    )
                    db.add(task_reference)
                task_reference.reference_version = pinned_reference.version
                task_reference.is_required = True
            if not db.query(TaskVersionResponsibility).filter(
                TaskVersionResponsibility.task_version_id == version.id,
                TaskVersionResponsibility.professional_role_id == role_key,
                TaskVersionResponsibility.responsibility_version_id == responsibility_version.id,
            ).first():
                db.add(TaskVersionResponsibility(
                    task_version_id=version.id,
                    professional_role_id=role_key,
                    responsibility_version_id=responsibility_version.id,
                ))
            db.query(TaskVersionResponsibility).filter(
                TaskVersionResponsibility.task_version_id == version.id,
                TaskVersionResponsibility.professional_role_id == role_key,
                TaskVersionResponsibility.responsibility_version_id
                != responsibility_version.id,
            ).delete(synchronize_session=False)
            task_rubric = db.query(TaskVersionRubric).filter(
                TaskVersionRubric.task_version_id == version.id,
                TaskVersionRubric.professional_role_id == role_key,
                TaskVersionRubric.work_type == item["work_type"],
            ).first()
            if task_rubric is None:
                task_rubric = TaskVersionRubric(
                    task_version_id=version.id,
                    professional_role_id=role_key,
                    work_type=item["work_type"],
                )
                db.add(task_rubric)
            task_rubric.selection_mode = "pinned"
            task_rubric.rubric_version_id = rubric.id

            records[slug] = {
                "tenant_id": tenant.id,
                "email": user.email,
                "password": "Phase46Pass123!",
                "role_id": role.id,
                "task_id": definition.id,
                "task_version_id": version.id,
                "reference_id": reference.id,
                "reference_version": reference.version,
                "references": [
                    {
                        "id": pinned_reference.id,
                        "version": pinned_reference.version,
                        "category": pinned_reference.category,
                    }
                    for pinned_reference in references
                ],
                "rubric_id": rubric.id,
                "rubric_version": rubric.version,
                "product_id": product.id if product else None,
                "responsibility_version_id": responsibility_version.id,
            }
        db.commit()
        if set(records) != {"marketing", "manufacturing", "software", "accounting"}:
            raise RuntimeError("Provisioning did not produce all four acceptance fixtures")
        for item in industries:
            fixture = records[item["slug"]]
            tenant_id = fixture["tenant_id"]
            user = db.query(User).filter(User.email == fixture["email"]).first()
            membership = db.query(Membership).filter(
                Membership.user_id == user.id if user else False,
                Membership.tenant_id == tenant_id,
            ).first()
            definition = db.get(TaskDefinition, fixture["task_id"])
            version = db.get(TaskDefinitionVersion, fixture["task_version_id"])
            reference = db.get(ReferenceDocument, fixture["reference_id"])
            rubric = db.get(RubricVersion, fixture["rubric_id"])
            product = db.get(Product, fixture["product_id"]) if fixture["product_id"] else None
            if (
                user is None
                or not user.is_active
                or membership is None
                or membership.subroles != [item["role_key"]]
                or db.get(ProfessionalRole, item["role_key"]) is None
                or definition is None
                or version is None
                or not version.is_current
                or not version.is_published
                or not db.query(TaskVersionRole).filter(
                    TaskVersionRole.task_version_id == version.id,
                    TaskVersionRole.professional_role_id == item["role_key"],
                ).first()
                or reference is None
                or reference.approval_status != "approved"
                or reference.version != fixture["reference_version"]
                or not db.query(TaskVersionReference).filter(
                    TaskVersionReference.task_version_id == version.id,
                    TaskVersionReference.tenant_id == tenant_id,
                    TaskVersionReference.reference_id == reference.id,
                    TaskVersionReference.reference_version == reference.version,
                    TaskVersionReference.is_required.is_(True),
                ).first()
                or rubric is None
                or rubric.work_type != item["work_type"]
                or not db.query(TaskVersionRubric).filter(
                    TaskVersionRubric.task_version_id == version.id,
                    TaskVersionRubric.professional_role_id == item["role_key"],
                    TaskVersionRubric.work_type == item["work_type"],
                    TaskVersionRubric.selection_mode == "pinned",
                    TaskVersionRubric.rubric_version_id == rubric.id,
                ).first()
                or not db.query(TaskVersionResponsibility).filter(
                    TaskVersionResponsibility.task_version_id == version.id,
                    TaskVersionResponsibility.professional_role_id == item["role_key"],
                    TaskVersionResponsibility.responsibility_version_id == fixture["responsibility_version_id"],
                ).first()
                or (
                    item["product"]
                    and (
                        product is None
                        or product.tenant_id != tenant_id
                        or not product.brand.strip()
                    )
                )
            ):
                raise RuntimeError(f"Incomplete acceptance fixture for {item['slug']}")
            for pinned_reference in fixture["references"]:
                persisted_reference = db.get(ReferenceDocument, pinned_reference["id"])
                if (
                    persisted_reference is None
                    or persisted_reference.approval_status != "approved"
                    or persisted_reference.version != pinned_reference["version"]
                    or not db.query(TaskVersionReference).filter(
                        TaskVersionReference.task_version_id == version.id,
                        TaskVersionReference.tenant_id == tenant_id,
                        TaskVersionReference.reference_id == persisted_reference.id,
                        TaskVersionReference.reference_version == persisted_reference.version,
                        TaskVersionReference.is_required.is_(True),
                    ).first()
                    or not db.query(
                        ProfessionalResponsibilityReference.reference_id
                    ).filter(
                        ProfessionalResponsibilityReference.version_id
                        == fixture["responsibility_version_id"],
                        ProfessionalResponsibilityReference.tenant_id == tenant_id,
                        ProfessionalResponsibilityReference.reference_id
                        == persisted_reference.id,
                        ProfessionalResponsibilityReference.reference_version
                        == persisted_reference.version,
                    ).first()
                ):
                    raise RuntimeError(
                        f"Unpinned or unapproved reference for {item['slug']}"
                    )
        return records
    finally:
        db.close()


def assert_acceptance_environment() -> None:
    from app.config import settings

    frontend_origin = os.environ.get("PHASE46_FRONTEND_ORIGIN")
    frontend_api = os.environ.get("PHASE46_FRONTEND_API_BASE")
    backend_port = int(os.environ.get("PHASE46_BACKEND_PORT", "8314"))
    frontend_port = int(os.environ.get("PHASE46_FRONTEND_PORT", "5184"))
    database_url = os.environ.get("DATABASE_URL", "")
    storage_path = Path(os.environ.get("STORAGE_PATH", "")).resolve()
    embedding_path = Path(os.environ.get("EMBEDDING_CACHE_DIR", "")).resolve()
    isolation_root = Path(os.environ.get("PHASE46_ISOLATION_ROOT", "")).resolve()
    if not os.getenv("PYTHON_DOTENV_DISABLED", "").lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("Dotenv loading must be disabled for Phase 4.6")
    if os.environ.get("GROQ_API_KEY", "").strip():
        raise RuntimeError("Paid inference credentials must be empty")
    if os.environ.get("KALAI_LIVE_PROVIDER_TESTS", "1") != "0":
        raise RuntimeError("Live provider tests must be disabled")
    if not settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED:
        raise RuntimeError("Mocked semantic verification must remain enabled")
    if not database_url.startswith("sqlite:///"):
        raise RuntimeError("DATABASE_URL must use the dedicated SQLite database")
    database_path = Path(database_url[len("sqlite:///"):]).resolve()
    if (
        database_path != isolation_root / "phase46.db"
        or storage_path != isolation_root / "storage"
        or embedding_path != isolation_root / "embeddings"
        or not database_path.parent.exists()
        or not storage_path.is_dir()
        or not embedding_path.is_dir()
    ):
        raise RuntimeError("Database, storage, and embedding cache must use existing isolated Phase 4.6 paths")
    if not frontend_origin or not frontend_api or frontend_api != f"http://127.0.0.1:{backend_port}":
        raise RuntimeError("The effective frontend API target must match the dedicated backend")
    if settings.CORS_ORIGINS != [frontend_origin]:
        raise RuntimeError("CORS_ORIGINS must contain only the dedicated frontend origin")
    if backend_port == frontend_port:
        raise RuntimeError("Backend and frontend acceptance ports must be different")
    for port in (backend_port, frontend_port):
        probe = socket.socket()
        try:
            probe.bind(("127.0.0.1", port))
        except OSError as exc:
            raise RuntimeError(f"Dedicated acceptance port {port} is not available") from exc
        finally:
            probe.close()


def write_acceptance_artifacts() -> None:
    artifact_dir = Path(os.environ["PHASE46_ARTIFACT_DIR"])
    artifact_dir.mkdir(parents=True, exist_ok=True)
    markdown = {
        "marketing-campaign-support.md": (
            "# Marketing campaign evidence\n"
            "Campaign claims must match the approved Phase46 Brand product information.\n"
            "Audience and channel context are supplied here; no unverified outcome is claimed.\n"
        ),
        "software-bug-evidence.md": (
            "# Bug investigation evidence\n"
            "Observed behavior: saving a valid form returns a visible error.\n"
            "Supporting note only; reproduction steps and application version are in task inputs.\n"
        ),
        "accounting-invoice-evidence.md": (
            "# Expense evidence\n"
            "Invoice is attached to support vendor, date, and expenditure amount.\n"
            "No applicable policy threshold or eligibility exception is supplied.\n"
        ),
    }
    for filename, content in markdown.items():
        (artifact_dir / filename).write_text(content, encoding="utf-8")

    def png_chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    width, height = 32, 24
    rows = []
    for y in range(height):
        pixels = bytearray()
        for x in range(width):
            pixels.extend((48, 96, 160) if 5 <= x < 27 and 4 <= y < 20 else (240, 240, 240))
        rows.append(b"\x00" + bytes(pixels))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + png_chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + png_chunk(b"IEND", b"")
    )
    (artifact_dir / "manufacturing-primary.png").write_bytes(png)


def main() -> None:
    assert_acceptance_environment()
    import app.ai_provider as ai_provider
    import app.evaluations as evaluations
    import app.copywriting as copywriting

    def create_text_provider() -> MockTextProvider:
        return MockTextProvider()

    def create_image_provider() -> MockImageProvider:
        return MockImageProvider()

    ai_provider.create_provider = create_text_provider
    ai_provider.create_image_provider = create_image_provider
    evaluations.create_provider = create_text_provider
    evaluations.create_image_provider = create_image_provider
    copywriting.create_provider = create_text_provider
    records = provision()
    write_acceptance_artifacts()
    report_path = Path(os.environ["PHASE46_PROVISION_REPORT"])
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(__import__("json").dumps(records, indent=2) + "\n", encoding="utf-8")
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PHASE46_BACKEND_PORT", "8314")), log_level="warning")


if __name__ == "__main__":
    main()

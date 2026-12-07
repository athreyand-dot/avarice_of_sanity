from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field


LocatorValidationState = Literal[
    "valid",
    "not_provided",
    "authorization_failed",
    "version_mismatch",
    "chunk_mismatch",
    "quote_not_contained",
    "artifact_identity_mismatch",
    "artifact_hash_mismatch",
]
SemanticSupportState = Literal[
    "supported",
    "unsupported",
    "inconclusive",
    "not_verified",
    "not_applicable",
]
EvidenceValidationState = Literal[
    "valid",
    "quote_not_contained",
    "identifier_mismatch",
    "authorization_failed",
    "version_mismatch",
    "semantic_support_unverified",
]
ProviderSemanticState = Literal["supported", "unsupported", "inconclusive"]


class SemanticCitation(BaseModel):
    reference_id: int = Field(gt=0)
    version: int = Field(ge=1)
    chunk_id: int = Field(gt=0)
    quote: str = Field(min_length=1, max_length=1200)


class SemanticVerificationResult(BaseModel):
    finding_id: str = Field(min_length=1, max_length=120)
    status: ProviderSemanticState
    explanation: str = Field(default="", max_length=500)
    citations: list[SemanticCitation] = Field(default_factory=list, max_length=5)


class SemanticVerificationBatch(BaseModel):
    results: list[SemanticVerificationResult] = Field(max_length=10)


class GuidanceItem(BaseModel):
    finding_type: Literal["evidence_supported", "suggestion", "unresolved", "conflicting_requirements"]
    applicable_requirement: str
    finding: str
    submission_evidence: list[str] = Field(default_factory=list)
    supporting_reference_evidence: list[str] = Field(default_factory=list)
    supporting_reference_locators: list[dict[str, Any]] = Field(default_factory=list)
    evidence_validation_state: EvidenceValidationState = "semantic_support_unverified"
    locator_validation_state: LocatorValidationState = "not_provided"
    semantic_support_state: SemanticSupportState = "not_applicable"
    explanation: str = ""
    recommended_corrective_action: str = ""
    missing_information: list[str] = Field(default_factory=list)
    uncertainty: str = ""
    responsibility_ids: list[str] = Field(default_factory=list)
    rubric_criterion_ids: list[str] = Field(default_factory=list)


_SUPPORT_SENSITIVE = re.compile(
    r"\b(?:"
    r"accuracy|accurate|approval|approved|authoritative|brand|compliance|compliant|documentation|"
    r"fact|factual|numerical|organizational|policy|procedure|responsibility|"
    r"threshold|vendor|"
    r"legal|mandatory|material|product|regulatory|safety|"
    r"reference|references|specification|specifications|technical|truth|verify|waterproof|"
    r"breathable|ingredient|allergen|performance|guarantee|certification"
    r")\b",
    re.IGNORECASE,
)
_MANDATORY_COMPLIANCE = re.compile(
    r"\b(?:mandatory|compliance|compliant|legal|regulatory|safety|standard|"
    r"specification|technical|certification)\b",
    re.IGNORECASE,
)


def is_support_sensitive(text: str, *, mandatory: bool = False) -> bool:
    return mandatory or bool(_SUPPORT_SENSITIVE.search(text))


def is_mandatory_compliance_requirement(text: str) -> bool:
    return bool(_MANDATORY_COMPLIANCE.search(text))


def validate_submission_quotes(
    quotes: list[str],
    *,
    source_text: str,
) -> tuple[EvidenceValidationState, list[str]]:
    invalid = [quote for quote in quotes if not quote or quote not in source_text]
    if invalid:
        return "quote_not_contained", invalid
    return "valid", []


def validate_reference_quote(
    quote: str,
    *,
    reference_excerpt: str,
) -> EvidenceValidationState:
    return "valid" if quote and quote in reference_excerpt else "quote_not_contained"


def validate_semantic_citation(
    citation: SemanticCitation,
    *,
    references: list[dict[str, Any]],
    authorized_reference_ids: set[int],
) -> LocatorValidationState:
    reference_id = citation.reference_id
    if reference_id not in authorized_reference_ids:
        return "authorization_failed"
    reference = next(
        (item for item in references if item.get("id") == reference_id),
        None,
    )
    if reference is None:
        return "authorization_failed"
    if reference.get("version") != citation.version:
        return "version_mismatch"
    chunks = reference.get("chunks")
    if not isinstance(chunks, list):
        return "chunk_mismatch"
    chunk = next(
        (
            item for item in chunks
            if isinstance(item, dict) and item.get("chunk_id") == citation.chunk_id
        ),
        None,
    )
    if chunk is None:
        return "chunk_mismatch"
    content = chunk.get("text")
    if not isinstance(content, str) or citation.quote not in content:
        return "quote_not_contained"
    return "valid"


def validate_primary_artifact(
    artifact: dict[str, Any] | None,
    *,
    submission_id: int,
    revision_id: int | None,
    content_sha256: str,
) -> LocatorValidationState:
    if artifact is None:
        return "valid"
    if (
        artifact.get("role") != "primary"
        or artifact.get("submission_id") != submission_id
        or artifact.get("revision_id") != revision_id
    ):
        return "artifact_identity_mismatch"
    if artifact.get("sha256") != content_sha256:
        return "artifact_hash_mismatch"
    return "valid"


def _result_for(
    results: dict[str, dict[str, Any]],
    finding_id: str,
) -> dict[str, Any]:
    result = results.get(finding_id)
    if result is None:
        return {
            "semantic_support_state": "not_verified",
            "locator_validation_state": "not_provided",
            "explanation": "No semantic verification result was available.",
            "supporting_reference_evidence": [],
        }
    return result


def build_guidance_items(
    *,
    draft: dict[str, Any],
    missing_evidence: list[str],
    verification_results: dict[str, dict[str, Any]] | None = None,
    evidence_need_coverage: list[dict[str, Any]] | None = None,
    include_supported_met: bool = False,
) -> list[dict[str, Any]]:
    results = verification_results or {}
    items: list[dict[str, Any]] = []
    for finding in draft.get("criteria", []) or []:
        if not isinstance(finding, dict):
            continue
        assessment = finding.get("assessment")
        criterion_key = str(finding.get("criterion_key") or "")
        verification = results.get(f"criterion:{criterion_key}", {})
        if assessment not in {"partial", "needs_work", "not_assessable"} and not (
            include_supported_met and assessment == "met"
            and verification.get("semantic_support_state") == "supported"
            and verification.get("locator_validation_state") == "valid"
        ):
            continue
        result = _result_for(results, f"criterion:{criterion_key}") if f"criterion:{criterion_key}" in results else {
            "semantic_support_state": "not_applicable",
            "locator_validation_state": "valid" if finding.get("evidence") else "not_provided",
            "explanation": "",
            "supporting_reference_evidence": [],
        }
        semantic_state = result["semantic_support_state"]
        locator_state = result["locator_validation_state"]
        if semantic_state == "supported" and locator_state == "valid":
            finding_type = "evidence_supported"
        elif semantic_state == "not_applicable":
            finding_type = "suggestion"
        else:
            finding_type = "unresolved"
        items.append(GuidanceItem(
            finding_type=finding_type,
            applicable_requirement=criterion_key or "rubric criterion",
            finding=str(finding.get("feedback") or ""),
            submission_evidence=[str(value) for value in finding.get("evidence", []) if isinstance(value, str)],
            supporting_reference_evidence=list(result.get("supporting_reference_evidence", [])),
            supporting_reference_locators=list(result.get("supporting_reference_locators", [])),
            evidence_validation_state=(
                locator_state if locator_state in {
                    "valid", "quote_not_contained", "authorization_failed", "version_mismatch"
                } else "semantic_support_unverified"
            ),
            locator_validation_state=locator_state,
            semantic_support_state=semantic_state,
            explanation=str(result.get("explanation") or finding.get("feedback") or ""),
            recommended_corrective_action=(
                str(finding.get("feedback") or "")
                if semantic_state in {"unsupported", "not_verified", "inconclusive"}
                else "Retain the supported claim and cite the current source." if assessment == "met" else ""
            ),
            uncertainty=(
                "The finding is not established by a locator alone."
                if semantic_state in {"not_verified", "inconclusive"}
                else ""
            ),
            rubric_criterion_ids=[criterion_key] if criterion_key else [],
        ).model_dump())

    for responsibility in draft.get("responsibility_assessments", []) or []:
        if not isinstance(responsibility, dict):
            continue
        state = responsibility.get("state")
        if state in {"insufficient_evidence", "conflict_detected"}:
            responsibility_id = str(responsibility.get("responsibility_id") or "")
            result = _result_for(results, f"responsibility:{responsibility_id}") if (
                f"responsibility:{responsibility_id}" in results
            ) else {
                "semantic_support_state": "not_applicable",
                "locator_validation_state": "valid" if responsibility.get("evidence") else "not_provided",
                "explanation": "",
                "supporting_reference_evidence": [],
            }
            semantic_state = result["semantic_support_state"]
            locator_state = result["locator_validation_state"]
            finding_type = (
                "conflicting_requirements" if state == "conflict_detected"
                else "unresolved"
            )
            items.append(GuidanceItem(
                finding_type=finding_type,
                applicable_requirement=str(
                    responsibility.get("reasoning_summary") or "professional responsibility"
                ),
                finding=str(responsibility.get("reasoning_summary") or ""),
                submission_evidence=[
                    str(value.get("quote"))
                    for value in responsibility.get("evidence", [])
                    if isinstance(value, dict) and value.get("quote")
                ],
                supporting_reference_evidence=list(result.get("supporting_reference_evidence", [])),
                supporting_reference_locators=list(result.get("supporting_reference_locators", [])),
                evidence_validation_state=(
                    locator_state if locator_state in {
                        "valid", "quote_not_contained", "authorization_failed", "version_mismatch"
                    } else "semantic_support_unverified"
                ),
                locator_validation_state=locator_state,
                semantic_support_state=semantic_state,
                explanation=str(result.get("explanation") or ""),
                missing_information=[
                    str(value) for value in responsibility.get("missing_information", [])
                    if isinstance(value, str)
                ],
                uncertainty="Definitive conclusion is unsupported by bounded evidence.",
                recommended_corrective_action=" ".join(
                    str(value) for value in responsibility.get("actionable_guidance", [])
                    if isinstance(value, str)
                ),
                responsibility_ids=[responsibility_id] if responsibility_id else [],
            ).model_dump())
    covered_messages = {
        str(item.get("missing_evidence"))
        for item in evidence_need_coverage or []
        if isinstance(item, dict) and item.get("missing_evidence")
    }
    for message in missing_evidence:
        if message in covered_messages:
            continue
        items.append(GuidanceItem(
            finding_type="unresolved",
            applicable_requirement="authoritative evidence",
            finding=message,
            evidence_validation_state="semantic_support_unverified",
            locator_validation_state="not_provided",
            semantic_support_state="not_verified",
            missing_information=[message],
            uncertainty="Required evidence is unavailable or missing.",
        ).model_dump())

    for coverage in evidence_need_coverage or []:
        if not isinstance(coverage, dict) or not coverage.get("missing_evidence"):
            continue
        state = coverage.get("coverage_status")
        if state not in {
            "missing_submission_information",
            "missing_authoritative_knowledge",
            "ambiguous",
            "conflicting_requirements",
            "stale_reference",
            "unavailable_reference",
            "not_supplied_context_budget",
            "not_attempted_budget",
        }:
            continue
        finding = str(coverage["missing_evidence"])
        items.append(GuidanceItem(
            finding_type=(
                "conflicting_requirements"
                if state == "conflicting_requirements"
                else "unresolved"
            ),
            applicable_requirement=str(coverage.get("requirement") or "task evidence need"),
            finding=finding,
            evidence_validation_state="semantic_support_unverified",
            locator_validation_state="not_provided",
            semantic_support_state="not_verified",
            explanation=finding,
            recommended_corrective_action=(
                "Provide the missing task information."
                if state == "missing_submission_information"
                else "Confirm or attach an applicable current authoritative reference."
                if state in {"missing_authoritative_knowledge", "stale_reference", "unavailable_reference"}
                else "Clarify the requirement and provide evidence that resolves the uncertainty."
            ),
            missing_information=[finding],
            uncertainty="The evaluation cannot establish this requirement from the available context.",
            responsibility_ids=[
                str(value) for value in coverage.get("responsibility_ids", [])
            ],
            rubric_criterion_ids=[
                str(value) for value in coverage.get("rubric_criterion_ids", [])
            ],
        ).model_dump())

    return items[:50]

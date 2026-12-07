import uvicorn

import app.main as main_module


def mock_clarification_questions(*, context, requirements):
    del context
    questions = []
    for requirement in requirements[:12]:
        questions.append(
            {
                "requirement_identifier": requirement["requirement_identifier"],
                "question_text": "What approval or review evidence applies to this work?",
                "explanation": requirement["reason"],
                "affected_work": requirement["affected_work"],
                "classification": requirement["classification"],
                "response_type": "short_text",
                "response_options": [],
                "evidence": [],
            }
        )
    return questions, {
        "provider_available": True,
        "provider_call_count": 1,
        "input_tokens": 75,
        "output_tokens": 25,
        "duration_ms": 8,
        "provider": "groq",
        "model": "mock-model",
    }


def mock_configuration_proposal(context):
    del context
    return {
        "roles": [
            {
                "entity_id": "browser-role",
                "name": "Quality Review Specialist",
                "description": "Guides quality review work.",
                "organizational_purpose": "Support quality review",
                "department_or_scope": "Operations",
                "match_type": "new_tenant_role",
                "source_claim_ids": [],
                "unresolved_assumptions": [],
            }
        ],
        "responsibilities": [
            {
                "entity_id": "browser-responsibility",
                "role_entity_id": "browser-role",
                "title": "Evidence review",
                "description": "Review submitted evidence against organizational requirements.",
                "classification": "quality",
                "priority": 50,
                "requirement_level": "advisory",
                "expected_outcomes": ["Review report"],
                "applicable_conditions": [],
                "required_authoritative_knowledge": ["browser-knowledge"],
                "source_claim_ids": [],
                "unresolved_assumptions": ["Approval policy is not supplied"],
            }
        ],
        "tasks": [
            {
                "entity_id": "browser-task",
                "name": "Quality inspection",
                "description": "Review quality inspection work.",
                "eligible_role_entity_ids": ["browser-role"],
                "responsibility_entity_ids": ["browser-responsibility"],
                "review_work_types": ["text"],
                "input_schema": [
                    {
                        "key": "inspection_evidence",
                        "label": "Inspection evidence",
                        "description": "Evidence from inspection",
                        "type": "long_text",
                        "required": True,
                        "multiple": False,
                        "options": [],
                    }
                ],
                "prerequisites": [
                    {
                        "kind": "required_field",
                        "field_key": "inspection_evidence",
                        "reason": "Evidence is required",
                    }
                ],
                "expected_deliverables": ["Inspection review report"],
                "completion_expectations": ["Cite evidence"],
                "knowledge_requirement_ids": ["browser-knowledge"],
                "rubric_criterion_ids": ["browser-clarity"],
                "dependency_ids": ["browser-role", "browser-responsibility"],
                "source_claim_ids": [],
                "unresolved_assumptions": ["Authoritative policy missing"],
            }
        ],
        "knowledge_requirements": [
            {
                "entity_id": "browser-knowledge",
                "related_entity_ids": ["browser-role", "browser-responsibility", "browser-task"],
                "required_information": "Approved inspection criteria",
                "reason": "Required to assess quality evidence",
                "existing_reference": None,
                "missing_knowledge": True,
                "classification": "required",
                "source_scope": "tenant",
                "conflicts": [],
            }
        ],
        "rubric_criteria": [
            {
                "key": "browser-clarity",
                "title": "Evidence clarity",
                "description": "Whether evidence is clear and specific.",
                "provisional_weight": 100,
                "assessment_basis": "Submitted evidence",
                "responsibility_entity_ids": ["browser-responsibility"],
                "required_evidence": ["Inspection evidence"],
                "source_claim_ids": [],
            }
        ],
        "dependencies": [
            {
                "source": "browser-responsibility",
                "target": "browser-role",
                "kind": "responsibility_depends_on_role",
            },
            {
                "source": "browser-task",
                "target": "browser-responsibility",
                "kind": "task_depends_on_responsibility",
            },
            {
                "source": "browser-task",
                "target": "browser-knowledge",
                "kind": "task_depends_on_knowledge",
            },
        ],
    }, {
        "provider_available": True,
        "provider_call_count": 1,
        "input_tokens": 200,
        "output_tokens": 90,
        "duration_ms": 18,
        "provider": "groq",
        "model": "mock-model",
    }


main_module.plan_clarification_questions = mock_clarification_questions
main_module.plan_configuration_proposal = mock_configuration_proposal


if __name__ == "__main__":
    uvicorn.run(main_module.app, host="127.0.0.1", port=8318)

# Organizational Inference Plan

**Status:** Architecture review only. No application logic, migration, provider call, permission change or workflow activation is included.

## 1. Existing capability assessment

| Capability | Assessment | Repository evidence |
|---|---|---|
| Tenant-scoped organizational context | Implemented | `OnboardingSession`, `OnboardingContextVersion` and session lookup are tenant-scoped. |
| Versioned context snapshots | Implemented | `OnboardingContextVersion` stores exact context versions. |
| Observed and claimed evidence | Partially implemented | `OnboardingClaim` retains origin, verification and authority, but it is tied mainly to onboarding and lacks general entity/relationship provenance. |
| Clarification gaps | Implemented | `ClarificationRequirement`, `ClarificationQuestion`, answer revisions and rounds exist. |
| Clarification sufficiency | Implemented | `ClarificationSufficiency` has sufficient, missing, ambiguous, conflicting and deferred states. |
| Adaptive clarification | Partially implemented | Questions are bounded and provider-generated, but baseline requirements currently add fixed questionnaire items. |
| DRAFT proposal generation | Implemented | `ConfigurationProposal` stores draft entities, dependencies, provenance and sufficiency. |
| Proposal review/publication | Implemented | Review decisions, invalidation, incremental expansion and publication services preserve existing active configuration until authorized. |
| Approved organizational knowledge | Implemented | Tenant references and exact approved/current/version checks are reusable. |
| Adaptive evidence retrieval | Implemented | Tenant/role/task/approval/current/product/reference filters and bounded retry exist. |
| Historical work evidence | Partially implemented | Submissions, revisions and immutable evaluation events exist, but no normalized organizational evidence inventory or relationship extraction is present. |
| Professional role and responsibility evidence | Implemented | Dynamic role registry, membership assignments and versioned responsibilities are reusable. |
| Task evidence | Implemented | Tenant task definitions, versions and published prerequisites provide structured work evidence. |
| Department inference | Missing | No Department entity or department membership model exists. |
| Entity/relationship inference | Missing | Existing proposals contain normalized entity/dependency JSON, but no tenant-wide inference identity, status or source lineage exists. |
| Observation/inference/confirmation separation | Missing | Claims are origin/verification/authority records, but not a general six-state inference model. |
| Continuous evidence-change detection | Partially implemented | Context versions, generation fingerprints and stale/superseded proposals exist; tenant-wide evidence scheduling and incremental comparison do not. |
| Work dependency execution | Missing | Task prerequisites are not work-item dependencies. |
| Handoff and notification support | Missing | No handoff or notification persistence exists. |
| External work mappings | Missing | External application/tenant/work mappings are not implemented. |

## 2. Authorized evidence inventory

The inference service may consume only authorized and tenant-scoped evidence:

- approved or explicit organizational documents;
- historical task submissions and revisions;
- completed or approved work records;
- existing employee work assignments;
- professional-role assignments;
- structured responsibilities;
- published task definitions and exact versions;
- approved references and exact source locators;
- approval records;
- work handoffs and output versions after dedicated workflow entities exist;
- historical onboarding context and clarification answers;
- evaluation history only when relevant and authorized;
- application metadata from registered mappings;
- explicitly authorized external events;
- current asset/work metadata;
- confirmed company policies.

Not in scope without a separate authorization/integration: email, private chat, covert activity monitoring or employee behavioral surveillance.

## 3. Inference-first onboarding

Inference must precede clarification:

1. Resolve the tenant and current employee/work context.
2. Read confirmed claims and existing organizational context.
3. Read clarification answers and unresolved, deferred or not-applicable requirements.
4. Inventory structured roles, responsibilities, tasks, references and submissions.
5. Attempt deterministic extraction from structured metadata.
6. Retrieve relevant approved documents and bounded historical evidence.
7. Produce candidate entities and relationships with source locators.
8. Reconcile observations, inferences and confirmed facts.
9. Ask only for a material gap that cannot be resolved and affects current work.

Baseline onboarding is reduced to genuinely missing identity and purpose. Existing evidence may satisfy all later fields. No department chart or complete role catalog is mandatory.

## 4. Observation, inference and confirmation states

Represent evidence through separate states:

- **Observed fact:** directly present in authorized source data.
- **Inferred relationship:** derived from one or more observations.
- **Confirmed fact:** established by authorized confirmation or authority.
- **Unresolved:** insufficient or unavailable evidence.
- **Conflicting:** incompatible evidence remains preserved.
- **Authorized operational configuration:** passed authorized review and publication.

Candidate inferences remain draft until separately confirmed or published. Chronological sequence does not imply causation or mandatory dependency. Repeated handling of financial reports does not imply head-of-function authority. Receiving a budget does not imply unrestricted document access.

## 5. Evidence-linked inference representation

Add a tenant-wide normalized organizational understanding model rather than replacing existing tables:

- `OrganizationalInference`
  - stable inference ID;
  - tenant ID;
  - entity or relationship type;
  - proposed interpretation;
  - verification and applicability status;
  - creation/update timestamps;
  - supersession and stale timestamps.
- `OrganizationalObservation`
  - source type and stable source ID;
  - exact source version;
  - evidence locator/excerpt;
  - observation timestamp;
  - tenant and actor/revision provenance.
- `OrganizationalInferenceSource`
  - inference ID;
  - observation ID;
  - support or contradiction role;
  - rationale.
- `OrganizationalConflict`
  - tenant and inference ID;
  - incompatible source IDs;
  - conflict type;
  - unresolved status.
- `OrganizationalRelationship`
  - tenant;
  - source and target stable entity IDs;
  - relationship type;
  - verification state;
  - exact source versions;
  - applicability/currentness;
  - operational activation state.

Candidate relationships include employee-role, employee-function, role-responsibility, responsibility-task, task-deliverable, deliverable-consumer, work dependency, reviewer, approver, department supply, and handoff recipient.

No graph database is justified by current evidence. SQLAlchemy relationship tables and bounded traversal reuse existing persistence and publication patterns. Graph retrieval may be reassessed only if relational traversal proves insufficient under measured workloads.

## 6. Provenance and versioning

Each inference retains:

- tenant ID;
- stable inference identifier;
- entity/relationship type;
- proposed interpretation;
- exact supporting source identifiers/versions;
- locators or exact excerpts;
- observation and update timestamps;
- rationale;
- contradictory evidence;
- missing evidence;
- verification status;
- applicability;
- related entity IDs.

Use SHA-256 context/fingerprint patterns already used by submission and proposal services. Superseded inferences remain queryable as history. Confirmed facts are never silently replaced by newer observations.

No confidence percentage is stored unless a later calibrated, human-reviewed model establishes a validated metric.

## 7. Sufficiency and retrieval-before-clarification

Extend existing clarification sufficiency rather than replacing it. Evidence decisions should assess:

- availability and relevance;
- source authority;
- consistency;
- number of plausible interpretations;
- currentness;
- necessity for the current task;
- operational/security risk;
- authorization completeness.

Material states:

- sufficient evidence;
- partially sufficient;
- missing evidence;
- ambiguous relationship;
- conflicting evidence;
- stale evidence;
- unavailable evidence;
- authorization unresolved.

For every gap:

1. inspect the current context;
2. inspect confirmed claims;
3. inspect answered clarification revisions;
4. retrieve tenant-authorized references;
5. inspect relevant task/role/submission history;
6. boundedly retry retrieval only if justified;
7. infer if sufficient;
8. ask a localized question only if uncertainty remains material.

Already resolved questions must be reused. Irrelevant ambiguity must not interrupt current work.

## 8. Targeted clarification rules

A clarification question is allowed only for:

- genuinely unavailable or insufficient evidence;
- materially different interpretations;
- conflicting authorized sources;
- stale or incomplete required authority;
- missing approval/permission evidence for a security-sensitive decision.

The question payload includes:

- unresolved information;
- why it is necessary;
- existing inference;
- evidence inspected;
- affected task/relationship;
- supported interpretations;
- an opportunity to correct or reject the inference.

No complete organizational questionnaire is regenerated for a localized gap.

## 9. Department inference

Candidate departments may be extracted from:

- shared task types;
- responsibilities;
- approved references;
- explicit assignments;
- repeated authorized handoffs;
- shared deliverables;
- repeated work objectives;
- existing department labels.

Employee names and personal characteristics must not be evidence. Department membership and professional role remain separate. Employees may have multiple candidates. Name similarity alone must not merge departments or roles.

Department and relationship candidates are contextual only until created or confirmed through the existing review/publication mechanism.

## 10. Cross-department relationship inference

Candidate dependencies are inferred only from evidence of:

- actual deliverable consumption;
- approval relationships;
- repeated authorized handoffs;
- work-item ordering that demonstrably carries the relevant output;
- current organizational policy;
- current task/role definitions.

Chronology alone remains advisory and cannot create a mandatory workflow dependency. Classification must distinguish:

- repeated chronological ordering;
- actual information dependency;
- mandatory;
- optional/advisory;
- approval;
- notification.

Exact source and output versions must be retained. Candidate activation requires authorization and publication.

## 11. Authorization boundary

Inference never:

- changes membership;
- assigns formal roles;
- grants document access;
- adds approval authority;
- activates dependencies;
- subscribes notification recipients;
- grants external application scopes;
- replaces an explicit permission with a derived interpretation.

Existing explicit authorization is sufficient and must not trigger redundant reconfirmation of low-risk context.

Before access, work or notification resolution, revalidate tenant, membership, department grant, role, work participation and document scope.

## 12. Continuous updates

Authorized evidence updates should trigger localized comparison:

- identify relevant source fingerprint changes;
- preserve confirmed facts;
- mark incompatible observations conflicting;
- supersede stale unconfirmed inferences;
- preserve historical versions;
- produce DRAFT expansion proposals for material changes;
- avoid full-organization reprocessing.

This is evidence accumulation, not employee monitoring or feedback-driven model retraining.

## 13. External application compatibility

External application input remains limited to necessary work context and permitted source identifiers. Kalai resolves:

- tenant;
- department mapping;
- professional role;
- task;
- responsibilities;
- authorized upstream deliverables;
- applicable approved knowledge.

If mapping or authorization remains unresolved, return a structured unresolved-context outcome. External metadata must not establish tenant identity or authorization.

## 14. Cost and performance controls

Use:

- structured model lookups before semantic retrieval;
- existing adaptive retrieval and at-most-one bounded retry;
- source fingerprints and generation fingerprints;
- incremental evidence processing;
- cached organizational understanding with invalidation;
- deduplicated observations and relationships;
- tenant/application inference counters;
- provider call gates;
- existing Groq configuration.

Do not call the model to reprocess unchanged information or send complete tenant history for a localized task.

## 15. Required schema and API changes

New persisted entities:

- organizational inference;
- organizational observation;
- inference-source support/contradiction;
- organizational relationship;
- conflict record.

Future dedicated organizational workflow checkpoint entities remain separate:

- department and membership;
- work item/output/dependency;
- handoff and notification.

Proposed APIs:

- evidence inventory and sufficiency resolution;
- candidate organization retrieval;
- localized inference refresh;
- candidate correction/confirmation;
- target clarification resolution;
- active configuration proposal publication.

Existing onboarding endpoints remain compatible. Standalone tasks require no department or inference fields.

## 16. Accuracy measurement

Use deterministic/mocked tests and human-reviewable live benchmarks:

- entity inference correctness;
- department association correctness;
- role inference correctness;
- relationship correctness;
- false-positive dependency rate;
- missed dependency rate;
- unnecessary/repeated clarification rate;
- ambiguity/conflict handling;
- provenance completeness;
- tenant isolation;
- authorization preservation;
- retrieval and provider-call count;
- incremental update correctness.

Mocked inference establishes functional behavior only. Live accuracy requires a human-reviewed expected organization and relationship dataset.

## 17. Implementation checkpoints

### Checkpoint A — Evidence inventory and inference contracts

- define observation/inference/relationship DTOs;
- create an evidence inventory service;
- reuse `OnboardingClaim`, answer, task, role, responsibility and reference records;
- no paid inference or permission activation.

### Checkpoint B — Deterministic extraction

- extract structured role/task/responsibility/submission relationships;
- remove fixed baseline clarification items where evidence establishes them;
- preserve conflicting and stale evidence;
- add deterministic tests.

### Checkpoint C — Bounded retrieval and sufficiency

- reuse adaptive retrieval;
- classify evidence sufficiency;
- resolve repeated/stale/irrelevant gaps;
- produce localized clarification requirements.

### Checkpoint D — Proposal and publication integration

- map candidates into existing DRAFT proposals;
- use review, invalidation and publication services;
- never activate inferred authorization or workflow state.

### Checkpoint E — Incremental updates

- detect source fingerprints and changed evidence;
- supersede stale inferences;
- preserve confirmed facts;
- create targeted DRAFT expansion proposals.

### Later organizational workflow discovery

Automatic monitoring, future-event workflow discovery and feedback learning remain separate. They are not authorized for the organizational inference checkpoints above.

## 18. Required decisions

Product owners must decide:

- whether candidate organizational entities remain tenant-local or share stable templates;
- department parent/team representation;
- employee multiple-function semantics;
- confirmation authority for organizational facts;
- whether publishing an inference can activate low-risk context only;
- workflow candidate review requirements;
- notification recipient confirmation policy;
- evidence retention and stale thresholds;
- external application consent and identity mapping.

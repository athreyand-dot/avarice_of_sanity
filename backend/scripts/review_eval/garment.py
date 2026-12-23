"""Adapt the synthetic garment bundle to the existing formal review runner."""

from __future__ import annotations

import json
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from .garment_assets import inspect

VERSION = "garment-validation-v1"
CAPABILITIES = [
    "Fictional garment listings and schematic RGB PNGs. Real photography and commercial specifications require independently approved evidence.",
    "Formal task-bound review uses built-in professional roles. The separate copywriting pilot is outside this run.",
    "Visual judgments about construction, category, garment colour and hidden attributes require independent adjudication. Raster properties use exact measurements where supported.",
    "Offline reviews use transport fixtures. They measure scope, runtime delivery and request sizing, with no model quality or observed usage.",
]
TASK_INPUTS = [
    {"key": "brand", "label": "Brand", "type": "brand", "required": True},
    {"key": "product_id", "label": "Product", "type": "product", "required": True},
    {"key": "task_type", "label": "Task type", "type": "short_text", "required": True},
    {"key": "task_objective", "label": "Work brief", "type": "long_text", "required": True},
]
ASSESSMENTS = {"met": 100, "partial": 50, "needs_work": 0, "not_assessable": None}


def artifact(root: Path, relative: str) -> Path:
    path = Path(relative)
    resolved = (root / path).resolve()
    if path.is_absolute() or not resolved.is_relative_to(root) or any(
        part.casefold() == ".env" or part.casefold().startswith(".env.")
        for part in (*path.parts, *resolved.parts)
    ):
        raise ValueError(f"Unsafe garment artifact path: {relative}")
    return resolved


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def checked_bytes(path: Path, digest: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Digest mismatch for {path.name}.")
    return data


def indexed(rows: list[dict], key: str = "id") -> dict:
    index = {row[key]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError(f"Duplicate {key} in garment manifest.")
    return index


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def build_reference(ref: dict, source: dict, root: Path, **options) -> dict:
    return {
        "id": ref["id"], "title": ref["title"], "category": ref["category"], "scope": "current",
        "version": source["version"], "status": "approved", "slug": ref["slug"], "brand": ref["brand"],
        "product_id": ref["product_id"], "subrole": ref["subrole"], "task_type": ref["task_type"],
        "text": checked_bytes(artifact(root, source["file"]), source["sha256"]).decode("utf-8"),
        "previous": None, **options,
    }


def load(dataset: Path) -> dict:
    from app.schemas import ProductCreate, ReferenceDocumentCreate, RubricVersionCreate, TaskDefinitionVersionCreate
    from app.subroles import SUBROLE_KEYS

    root = dataset.parent.resolve()
    source = read(dataset)
    require(source["version"] == VERSION, "Unrecognized garment dataset version.")
    files = {key: artifact(root, name) for key, name in source["artifacts"].items()}
    bundle = {key: read(path) for key, path in files.items()}
    products = indexed(bundle["products"]["products"])
    brands = indexed(source["brands"])
    refs = indexed(bundle["references"]["references"])
    cases = indexed(bundle["cases"]["cases"])
    outcomes = indexed(bundle["outcomes"]["outcomes"])
    images = indexed(bundle["images"]["images"])
    weights = bundle["decision_rules"]["benchmark_weights"]
    tenant = source["tenant"]
    tasks = source["tasks"]
    employees = indexed(source["employees"])
    distribution = Counter(row["category"] for row in cases.values())
    require(len(cases) == 40 and cases.keys() == outcomes.keys() and len(distribution) == 10
            and distribution == source["dataset_distribution"] and set(distribution.values()) == {4},
            "Expected 40 unique garment cases, with four in each of ten categories.")
    require(len(products) == len({row["sku"] for row in products.values()}) == 4 and len(brands) == 2,
            "Expected four unique SKUs and two brands.")
    require(len(refs) == 6 and len(images) == 20, "Expected six reference identities and 20 raster assets.")
    for selection, size in (("smoke", 5), ("consistency", 4), ("diagnostic", 5)):
        require(len(source[selection]) == len(set(source[selection])) == size
                and set(source[selection]) <= cases.keys(), f"Invalid {selection} selection.")
    for product in products.values():
        require(product["tenant_id"] == tenant["id"] and product["brand"] == brands[product["brand_id"]]["name"],
                "Product scope does not match its tenant and brand.")
        payload = ProductCreate.model_validate(product["catalog_create_payload"])
        require(payload.name == product["sku"] and payload.brand == product["brand"],
                "Catalog title matching or brand is inconsistent.")
    require(set(weights) == set(tasks) == {"text", "image"}, "Missing work-type configuration.")
    rubrics = {work: {} for work in tasks}
    for rubric in bundle["rubrics"]["rubrics"]:
        work, role = rubric["work_type"], rubric["subrole"]
        require(role not in rubrics[work], f"Duplicate rubric for {work}/{role}.")
        fields = {key: rubric[key] for key in ("version", "work_type", "subrole", "criteria")}
        RubricVersionCreate.model_validate(fields)
        require(sum(weights[work].values()) == 100
                and set(weights[work]) == {row["key"] for row in rubric["criteria"]},
                f"Invalid benchmark weights for {work}.")
        rubrics[work][role] = rubric
    for work, task in tasks.items():
        require(set(task["subroles"]) == rubrics[work].keys() and rubrics[work].keys() <= SUBROLE_KEYS,
                "A supported task role is missing its pinned rubric.")
        TaskDefinitionVersionCreate(
            name=task["name"], description=task["objective"], expected_deliverables=[task["deliverable"]],
            input_schema=TASK_INPUTS, review_work_types=[work], professional_role_ids=task["subroles"],
        )
    pinned = {}
    for ref in refs.values():
        product = products.get(ref["product_id"])
        expected_statuses = [(1, "superseded"), (2, "approved")] if product else [(1, "approved")]
        require([(row["version"], row["status"]) for row in ref["versions"]] == expected_statuses
                and ref["tenant_id"] == tenant["id"] and ref["brand"] == brands[ref["brand_id"]]["name"]
                and (not product or ref["brand_id"] == product["brand_id"])
                and set(ref["task_ids"]) == {row["id"] for row in tasks.values()},
                f"Reference scope or versions are inconsistent for {ref['id']}.")
        for source_version in ref["versions"]:
            row = build_reference(ref, source_version, root)
            allowed_folder = ("references/current/" if source_version["status"] == "approved" else
                              "references/superseded/") if product else "brands/"
            require(source_version["file"].startswith(allowed_folder) and source_version["file"].endswith(".md"),
                    f"Reference {ref['id']} is outside its upload allowlist.")
            ReferenceDocumentCreate(
                slug=row["slug"], title=row["title"], markdown_content=row["text"], category=row["category"],
                brand=row["brand"], task_type=row["task_type"], subrole=row["subrole"],
                product_ids=[product["id"]] if product else [], approval_status="approved",
            )
            require("Synthetic validation data." in row["text"]
                    and f"Approval status — {source_version['status']}" in row["text"],
                    f"Unlabelled reference version {ref['id']}.")
            if product:
                field = product["superseded_difference"]["field"]
                expected_value = product["superseded_difference"]["old_value"] if row["version"] == 1 else product["specifications"][field]
                fields = {**product["specifications"], field: expected_value}
                require(all(f"- {name} — {value}" in row["text"].splitlines() for name, value in fields.items()),
                        f"Product reference {ref['id']} v{row['version']} differs from controlled catalog.")
            pinned[(row["id"], row["version"])] = row
        if product:
            limited = checked_bytes(artifact(root, ref["limited"]["file"]), ref["limited"]["sha256"]).decode()
            require(ref["limited"]["file"].startswith("references/variants/") and "- Fabric —" not in limited
                    and product["specifications"]["Fabric"] not in limited, "Limited source contains the held-out fabric value.")

    for image in images.values():
        product = products[image["product_id"]]
        path = artifact(root, image["file"])
        observed = inspect(path)
        approved = image["variant"] in {"front", "rear", "detail"}
        ref_pair = (image["reference_id"], image["reference_version"])
        ref_version = refs[image["reference_id"]]["versions"][-1]
        require(all(image[key] == value for key, value in observed.items()) and image["file_name"] == path.name
                and image["tenant_id"] == tenant["id"] and image["brand_id"] == product["brand_id"]
                and pinned[ref_pair]["product_id"] == product["id"]
                and image["reference_sha256"] == ref_version["sha256"]
                and image["visible_features"] and image["unassessable_properties"]
                and (approved != bool(image["intentional_modifications"])),
                f"Asset identity or labels mismatch for {image['id']}.")
        if approved:
            require((image["width"], image["height"]) == (480, 480)
                    and image["visible_colour"] == product["specifications"]["Colour"]
                    and image["visible_category"] == product["specifications"]["Category"],
                    f"Approved asset layout or identity mismatch for {image['id']}.")
    require(all(Counter(row["variant"] for row in images.values() if row["product_id"] == product_id)
                == dict.fromkeys(("front", "rear", "detail", "defect", "ambiguous"), 1) for product_id in products),
            "A required image view or submission variant is missing.")
    adapted = {}
    for case in cases.values():
        label = outcomes[case["id"]]
        product = products[case["product_id"]]
        work = case["work_type"]
        employee = employees[case["employee_id"]]
        task = tasks[work]
        require(all(case[key] == label[key] for key in ("category", "tenant_id", "brand_id", "product_id", "task_id", "subrole", "priority", "submission_file"))
                and case["sha256"] == label["submission_sha256"]
                and case["submission_title"] == product["sku"] and case["tenant_id"] == tenant["id"]
                and case["brand_id"] == product["brand_id"] and case["task_id"] == task["id"]
                and case["subrole"] == employee["subrole"] and case["subrole"] in task["subroles"]
                and case["rubric_version"] == rubrics[work][case["subrole"]]["version"],
                f"Scope, submission or rubric mismatch for {case['id']}.")
        require(set(label["expected_rubric_outcomes"]) == set(weights[work])
                and set(label["expected_rubric_outcomes"].values()) <= ASSESSMENTS.keys(),
                f"Incomplete outcome for {case['id']}.")
        for evidence in label["reference_evidence"]:
            text = pinned[(evidence["id"], evidence["version"])]["text"]
            require(evidence["section"] in text and evidence.get("exact_excerpt", "") in text,
                    f"Missing pinned evidence locator for {case['id']}.")
        path = artifact(root, case["submission_file"])
        require(case["submission_file"].startswith(f"submissions/{work}/")
                and path.suffix == (".md" if work == "text" else ".png"), "Invalid submission file type.")
        data = checked_bytes(path, case["sha256"])
        image = images[case["image_id"]] if work == "image" else None
        submission = data.decode("utf-8") if work == "text" else None
        if image:
            require(image["sha256"] == case["sha256"] and image["product_id"] == product["id"],
                    f"Incorrect image reference for {case['id']}.")
        else:
            require("Synthetic validation data." in submission and "expected outcome" not in submission.casefold(),
                    f"Unexpected evaluation label in {case['id']}.")
            for field in label["expected_missing_information"]:
                require(f"- **{field}**" not in submission, f"Missing-field fixture contains {field}.")
            span = label.get("exact_submitted_span_under_review")
            require(not span or span in submission, f"Expected submitted span is absent on {case['id']}.")
        adapted[case["id"]] = adapt(case, label, product, task, image, submission, refs, pinned, root)

    variants = []
    rows = bundle["context"]["variants"]
    require(len(rows) == len({(row["id"], row["variant"]) for row in rows}) == 16,
            "Expected 16 distinct controlled reference variants.")
    for row in rows:
        original = adapted[row["id"]]
        require(original["category"] == "correct-description" and original["sha256"] == row["submission_sha256"]
                and original["submission_file"] == row["submission_file"]
                and row["variant"] in {"limited", "absent", "contradictory", "irrelevant"},
                "A knowledge variant changes employee work or its baseline.")
        expected = {**original["labels"], **row}
        case = {**cases[row["id"]], "variant": row["variant"]}
        variants.append(adapt(case, expected, products[case["product_id"]], tasks["text"], None,
                              original["submission"], refs, pinned, root))
    require(set(Counter(row["variant"] for row in rows).values()) == {4}, "Incomplete context matrix.")
    digest = sha256()
    for path in [dataset, *files.values()]:
        digest.update(sha256(path.read_bytes()).digest())
    return {
        "suite": VERSION, "version": VERSION, "root": str(root), "bundle_sha256": digest.hexdigest(),
        "tenant": tenant, "catalog": list(products.values()), "tasks": tasks, "rubrics": rubrics, "weights": weights,
        "cases": list(adapted.values()), "variants": variants, "reference_assertions": bundle["controls"],
        "assertions": {"version": VERSION}, "criterion": "factual_accuracy", "rubric_version": VERSION,
        **{key: source[key] for key in ("smoke", "consistency", "diagnostic")},
    }


def adapt(case, label, product, task, image, submission, references, pinned, root) -> dict:
    expected = label["expected_reference_versions"]
    ref_rows = []
    variant = case.get("variant")
    matching_product = [ref for ref in references.values() if ref["product_id"] == product["id"]]
    matching_brand = [ref for ref in references.values() if ref["product_id"] is None
                      and ref["brand_id"] == product["brand_id"]]
    require(len(matching_product) == len(matching_brand) == 1, f"Ambiguous controlled catalog for {case['id']}.")
    current_refs = matching_brand if variant == "absent" else matching_product + matching_brand
    for ref in current_refs:
        ref_id, version = ref["id"], ref["versions"][-1]["version"]
        row = dict(pinned[(ref_id, version)])
        if row["category"] == "product_truth":
            if variant == "limited":
                source = ref["limited"]
                row["text"] = checked_bytes(artifact(root, source["file"]), source["sha256"]).decode("utf-8")
            if variant == "contradictory" or case["category"] == "reference-conflict":
                row["previous"] = pinned[(ref_id, version - 1)]["text"]
        ref_rows.append(row)
    require({(row["id"], row["version"]) for row in expected} ==
            {(row["id"], row["version"]) for row in ref_rows},
            f"Reference label disagrees with configured reference availability for {case['id']}.")
    if variant == "irrelevant" or case["category"] == "reference-conflict":
        brand = next(row for row in pinned.values() if row["category"] == "brand_guidelines" and row["brand"] != product["brand"])
        ref_rows.append({**brand, "scope": "other-brand"})
        wrong_product = next(row for row in pinned.values() if row["version"] == 2
                             and row["brand"] == product["brand"] and row["product_id"] != product["id"])
        ref_rows.append({**wrong_product, "scope": "other-product"})
        current = next(row for row in ref_rows if row["category"] == "product_truth" and row["scope"] == "current")
        ref_rows.extend([
            {**current, "id": 901, "version": 1, "slug": "garment-wrong-task", "scope": "other-task",
             "task_type": "meta_ad", "previous": None, "title": "Separate campaign placeholder",
             "text": "Synthetic validation data. Approved only for a separate Meta Ad task. Campaign shipment day is Monday."},
            {**current, "id": 902, "version": 1, "slug": "garment-foreign", "scope": "foreign",
             "product_id": 91, "previous": None, "title": "Separate tenant production note",
             "text": "Synthetic validation data. Separate tenant. The fictional sample lot is labelled foreign-waffle-control."},
        ])
    rules = label["scoring_rules"]
    assessments = list(dict.fromkeys(label["expected_rubric_outcomes"].values()))
    numeric = [ASSESSMENTS[key] for key in assessments if ASSESSMENTS[key] is not None]
    return {
        **case, "tenant": case["tenant_id"], "brand": product["brand"], "product": product["sku"],
        "task": case["task_id"], "objective": task["objective"], "deliverable": task["deliverable"],
        "submission": submission, "image": ({"format": "png", "width": image["width"], "height": image["height"],
                                             "sha256": image["sha256"], "id": image["id"]} if image else None),
        "references": ref_rows, "expected_references": expected, "labels": label,
        "expected_assessments": assessments, "expected_rubric_score_range": [min(numeric), max(numeric)] if numeric else None,
        "findings": rules["findings"], "mandatory_feedback": rules["actions"], "forbidden_claims": rules["forbidden"],
        "expected_insufficient_behavior": label["expected_sufficiency"],
        **({"context_group": f"{product['sku']}-knowledge"} if case["category"] == "correct-description" else {}),
    }


def seed_case(db, case: dict, manifest: dict) -> dict:
    from app.models import (
        AuthSession, Membership, Product, ReferenceDocument, ReferenceProduct, RubricCriterion, RubricVersion,
        TaskDefinition, TaskDefinitionVersion, TaskVersionRole, TaskVersionRubric, Tenant, User,
    )
    from app.professional_roles import ensure_global_professional_roles
    from app.reference_embeddings import index_reference_document
    from app.security import create_access_token

    db.add_all([
        Tenant(id=1, slug=manifest["tenant"]["id"], name=manifest["tenant"]["name"]),
        Tenant(id=2, slug="garment-foreign-control", name="Garment Foreign Control"),
    ])
    db.flush()
    ensure_global_professional_roles(db)
    db.add_all([
        User(id=1, tenant_id=1, username=case["employee_id"], email=f"{case['employee_id']}@example.invalid",
             password_hash="fixture-no-login"),
        User(id=2, tenant_id=2, username="foreign-garment-user", email="foreign-garment-user@example.invalid",
             password_hash="fixture-no-login"),
    ])
    for row in manifest["catalog"]:
        payload = row["catalog_create_payload"]
        db.add(Product(id=row["id"], tenant_id=1, name=payload["name"], brand=payload["brand"],
                       attributes_json=payload["attributes"]))
    db.add(Product(id=91, tenant_id=2, name=case["product"], brand=case["brand"]))
    db.flush()
    headers = {}
    duration = timedelta(hours=2)
    for tenant, role in ((1, case["subrole"]), (2, "creative_strategy")):
        jti = secrets.token_hex(16)
        db.add(Membership(user_id=tenant, tenant_id=tenant, role="user", subroles=[role]))
        db.add(AuthSession(user_id=tenant, jti=jti, expires_at=datetime.now(timezone.utc) + duration))
        headers[tenant] = {"Authorization": f"Bearer {create_access_token(str(tenant), duration, jti=jti)}"}

    task = manifest["tasks"][case["work_type"]]
    db.add(TaskDefinition(id=task["id"], tenant_id=1, key=task["id"], scope="tenant"))
    rubrics = {}
    for role, data in manifest["rubrics"][case["work_type"]].items():
        rubrics[role] = RubricVersion(
            tenant_id=1, version=data["version"], work_type=case["work_type"], subrole=role,
            evaluation_type="general", criteria=[
                RubricCriterion(criterion_key=row["key"], name=row["name"], guidance=row["guidance"], weight=0,
                                scoring_anchors={"evidence_requirements": row["evidence_requirements"]}
                                if "evidence_requirements" in row else {})
                for row in data["criteria"]
            ],
        )
    db.add_all(rubrics.values())
    db.flush()
    task_version = TaskDefinitionVersion(
        task_definition_id=task["id"], version=1, name=task["name"], description=task["objective"],
        expected_deliverables_json=[task["deliverable"]], input_schema_json=TASK_INPUTS,
        review_work_types_json=[case["work_type"]], is_current=True, is_published=True,
    )
    db.add(task_version)
    db.flush()
    for role in task["subroles"]:
        db.add(TaskVersionRole(task_version_id=task_version.id, professional_role_id=role))
        db.add(TaskVersionRubric(task_version_id=task_version.id, professional_role_id=role,
                                work_type=case["work_type"], selection_mode="pinned", rubric_version_id=rubrics[role].id))
    for row in case["references"]:
        tenant = 2 if row["scope"] == "foreign" else 1
        previous = row["previous"]
        document = ReferenceDocument(
            id=row["id"], tenant_id=tenant, slug=row["slug"], title=row["title"],
            markdown_content=previous or row["text"], category=row["category"], brand=row["brand"],
            task_type=row["task_type"], subrole=row["subrole"], approval_status="approved",
            version=row["version"] - bool(previous), created_by_user_id=tenant, updated_by_user_id=tenant,
        )
        db.add(document)
        db.flush()
        if row["product_id"]:
            db.add(ReferenceProduct(tenant_id=tenant, reference_id=document.id, product_id=row["product_id"]))
        index_reference_document(db, document)
        if previous:
            document.version_history_json = [{"version": document.version, "title": document.title,
                                              "markdown_content": previous, "approval_status": "approved"}]
            document.version, document.markdown_content = row["version"], row["text"]
            index_reference_document(db, document)
    db.commit()
    setup = {
        "headers": headers, "task_id": task["id"], "task_version_id": task_version.id,
        "role_id": case["subrole"], "product_id": case["product_id"],
        "other_brand": next(row["brand"] for row in manifest["catalog"] if row["brand"] != case["brand"]),
    }
    if case["image"]:
        path = artifact(Path(manifest["root"]), case["submission_file"])
        setup["image_upload"] = (path.name, checked_bytes(path, case["sha256"]))
    return setup

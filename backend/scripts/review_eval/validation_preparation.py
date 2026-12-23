"""Offline validation-preparation checks for the synthetic garment suite.

Every subcommand is read-only with respect to the application, the dataset and earlier
checkpoints. None of them sends a provider request: ``prepare`` writes a new checkpoint
in the runner's own format but never calls ``execute``.

    python -m scripts.review_eval.validation_preparation verify-dataset <out.json> [--capture <garment.json>]
    python -m scripts.review_eval.validation_preparation prepare <run-dir> [--with-formal-smoke] [--link-run <run-dir>]
    python -m scripts.review_eval.validation_preparation admission <criterion-reservations.json> <out.json> [--eligibility <json>]
    python -m scripts.review_eval.validation_preparation verify-checkpoint <run-dir> [--expect-sha256 <hex>]
    python -m scripts.review_eval.validation_preparation history-replay <executed-run-dir> <out.json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

# Set before any application import: no dotenv, no credential, offline embeddings.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["GROQ_API_KEY"] = ""
os.environ.setdefault("GROQ_MODEL", "openai/gpt-oss-120b")
os.environ.setdefault("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")

from PIL import Image  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
DATASET = BACKEND / "evaluation" / "garment_validation_v1"
CONFIG = DATASET / "manifests" / "runner-config.json"
EXPECTED_MODELS = {"text": "openai/gpt-oss-120b", "image": "qwen/qwen3.8-27b"}

# The seven live diagnostic configurations: (case, variant). Requirement numbers follow the checklist.
SEVEN_CASE_BATCH = [
    ("GAR-01", "original", 1, "Correct garment description"),
    ("GAR-05", "original", 2, "Incorrect product specification"),
    ("GAR-21", "original", 3, "Unsupported marketing or performance claim"),
    ("GAR-01", "limited", 4, "Partially available approved product facts"),
    ("GAR-01", "absent", 5, "Absent approved product facts"),
    ("GAR-30", "original", 6, "Defective garment illustration"),
    ("GAR-33", "original", 7, "Obstructed or ambiguous garment illustration"),
]
BATCH_ID = "garment-live-diagnostic-seven-v1"
# Version B (approved configuration): the formal five smoke cases plus the seven diagnostic configurations.
FORMAL_SMOKE = ("GAR-01", "GAR-02", "GAR-03", "GAR-04", "GAR-05")
VERSION_B = tuple(dict.fromkeys([(case, "original") for case in FORMAL_SMOKE]
                                + [(case, variant) for case, variant, _, _ in SEVEN_CASE_BATCH]))
VERSION_B_DIR = BACKEND / "storage" / "validation-preparation-20261210" / "live-diagnostic" / "seven-case-with-formal-smoke"
VERSION_B_SHA256 = "f9c0b89af48176baa9500ae8c12a256803734c401aa73c5557905c5357210e9a"
PREPARED_BLOCKER = "Prepared for a separately authorized execution."
QUOTA_LEDGER = BACKEND / "storage" / "ai-review-quota" / "limits.sqlite3"
RETRIEVAL_ALLOWED_PREFIXES = ("brands/", "references/current/", "references/superseded/", "references/variants/")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_new(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


class Checks:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, name: str, passed: bool, evidence) -> None:
        self.rows.append({"check": name, "passed": bool(passed), "evidence": evidence})

    @property
    def failed(self) -> list[dict]:
        return [row for row in self.rows if not row["passed"]]


def raster(path: Path) -> dict:
    """Independent decode; mirrors the manifest field meanings, not the generator code."""
    data = path.read_bytes()
    with Image.open(path) as image:
        image.load()
        fmt, mode = image.format, image.mode
        rgb = image.convert("RGB")
    width, height = rgb.size
    pixels = rgb.load()
    histogram = Counter(rgb.getdata())
    edges = ({pixels[x, y] for x in range(width) for y in (0, height - 1)}
             | {pixels[x, y] for y in range(height) for x in (0, width - 1)})
    background = pixels[0, 0]
    xs, ys = [], []
    for y in range(height):
        for x in range(width):
            if pixels[x, y] != background:
                xs.append(x)
                ys.append(y)
    bounds = [min(xs), min(ys), max(xs) + 1, max(ys) + 1] if xs else None
    return {
        "format": fmt, "mode": mode, "width": width, "height": height, "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "palette_size": len(histogram),
        "outer_edge_uniform": len(edges) == 1, "outer_edge_colours_rgb": sorted(map(list, edges)),
        "foreground_bounds_half_open": bounds,
        "pixel_counts": {",".join(map(str, key)): value for key, value in sorted(histogram.items())},
    }


def image_property_classes(image: dict, product: dict, reference: dict) -> dict:
    hidden = list(image["unassessable_properties"])
    return {
        "image_id": image["id"], "file": image["file"], "variant": image["variant"], "view_type": image["view_type"],
        "directly_visible": {
            "category": image["visible_category"], "colour": image["visible_colour"],
            "features": image["visible_features"], "regions": image["visible_regions"],
            "closures": image["visible_closures"], "pockets": image["visible_pockets"],
            "background": image["background"], "garment_count": image["garment_count"],
            "additional_visible_objects": image["additional_visible_object_count"],
            "intentional_modifications": image["intentional_modifications"],
        },
        "objectively_measurable": {
            key: image[key] for key in ("width", "height", "size_bytes", "sha256", "format", "palette_size",
                                        "outer_edge_uniform", "outer_edge_colours_rgb", "foreground_bounds_half_open")
        },
        "established_by_approved_reference": {
            "reference_id": reference["id"], "reference_version": 2, "reference_sha256": image["reference_sha256"],
            "facts": product["specifications"],
        },
        "subjective_assessment": [
            "Brand-appropriate presentation against the brand guide (brand_compliance)",
            "Overall suitability of the illustration for a listing (visual_accuracy narrative)",
        ],
        "hidden_or_unassessable": hidden,
        "requires_human_adjudication": [
            "visible_category", "visible_colour name for the decoded RGB", "visible_features and regions",
            "view_type", *(["intentional modification verdict"] if image["intentional_modifications"] else []),
        ],
    }


def verify_dataset(output: Path, capture: Path | None) -> int:
    from scripts import ai_review_eval as runner
    from scripts.review_eval.garment import load

    checks = Checks()
    manifest_path = DATASET / "dataset-manifest.json"
    source = read(manifest_path)
    products = {row["id"]: row for row in read(DATASET / "manifests/product-catalog.json")["products"]}
    refs = {row["id"]: row for row in read(DATASET / "manifests/reference-versions.json")["references"]}
    images = {row["id"]: row for row in read(DATASET / "manifests/image-manifest.json")["images"]}
    cases = {row["id"]: row for row in read(DATASET / "manifests/test-cases.json")["cases"]}
    outcomes = {row["id"]: row for row in read(DATASET / "ground_truth/expected-outcomes.json")["outcomes"]}
    variants = read(DATASET / "ground_truth/knowledge-variants.json")["variants"]
    controls = read(DATASET / "ground_truth/visual-controls.json")
    rubrics = read(DATASET / "rubrics/garment-rubrics-v1.json")["rubrics"]

    # 1. Loader validation (the runner's own integrity rules) and the 64-configuration plan.
    try:
        manifest = load(manifest_path)
        plan = runner.build_plan(SimpleNamespace(mode="full", offline=True, use_app_dotenv=False), manifest, None)
        loader_ok, loader_error = True, None
    except Exception as exc:  # report, do not mask
        manifest, plan, loader_ok, loader_error = None, [], False, f"{type(exc).__name__}: {exc}"
    checks.add("Runner loader validation", loader_ok, loader_error or "garment.load accepted the bundle")
    if manifest:
        keys = Counter((row["case"]["id"], row["trial"], row["case"].get("variant", "original")) for row in plan)
        checks.add("64 planned execution configurations", len(plan) == 64 and len(keys) == 64, {
            "total": len(plan),
            "originals": sum(1 for row in plan if row["trial"] == 1 and row["case"].get("variant", "original") == "original"),
            "repeat_trials": sum(1 for row in plan if row["trial"] > 1),
            "knowledge_variants": sum(1 for row in plan if row["case"].get("variant", "original") != "original"),
            "bundle_sha256": manifest["bundle_sha256"],
        })

    # 2. Scope counts.
    brands = {row["id"]: row for row in source["brands"]}
    checks.add("Four synthetic products", len(products) == 4 and len({p["sku"] for p in products.values()}) == 4,
               sorted(f"{p['sku']} {p['name']} ({p['brand']})" for p in products.values()))
    checks.add("Two fictional brands", len(brands) == 2 and {p["brand_id"] for p in products.values()} == set(brands),
               sorted(row["name"] for row in brands.values()))
    approved = [i for i in images.values() if i["variant"] in {"front", "rear", "detail"}]
    altered = [i for i in images.values() if i["variant"] in {"defect", "ambiguous"}]
    checks.add("Twelve approved schematic illustrations",
               len(approved) == 12 and all(i["approval_status"] == "approved for synthetic evaluation"
                                          and i["file"].startswith("images/approved/") for i in approved),
               sorted(i["id"] for i in approved))
    checks.add("Eight controlled visual variants",
               len(altered) == 8 and all(i["approval_status"] == "unapproved submission variant"
                                         and i["file"].startswith("images/defective/") and i["intentional_modifications"]
                                         for i in altered),
               {i["id"]: i["intentional_modifications"] for i in altered})
    text_cases = [c for c in cases.values() if c["work_type"] == "text"]
    image_cases = [c for c in cases.values() if c["work_type"] == "image"]
    checks.add("Forty employee submissions", len(cases) == 40 and len(text_cases) == 28 and len(image_cases) == 12
               and cases.keys() == outcomes.keys(),
               {"text": len(text_cases), "image": len(image_cases),
                "categories": dict(Counter(c["category"] for c in cases.values()))})

    # 3. Hashes for every referenced file, and no unlisted files.
    listed: dict[str, str] = {}
    for ref in refs.values():
        for version in ref["versions"]:
            listed[version["file"]] = version["sha256"]
        if "limited" in ref:
            listed[ref["limited"]["file"]] = ref["limited"]["sha256"]
    for image in images.values():
        listed[image["file"]] = image["sha256"]
    for case in cases.values():
        listed[case["submission_file"]] = case["sha256"]
    hash_mismatches = {name: {"recorded": digest, "observed": sha(DATASET / name) if (DATASET / name).is_file() else None}
                       for name, digest in listed.items()
                       if not (DATASET / name).is_file() or sha(DATASET / name) != digest}
    checks.add("Recorded SHA-256 for every reference, image and submission", not hash_mismatches,
               {"files_checked": len(listed), "mismatches": hash_mismatches})
    on_disk = {p.relative_to(DATASET).as_posix() for folder in ("brands", "references", "images", "submissions")
               for p in (DATASET / folder).rglob("*") if p.is_file()}
    product_md = {p.relative_to(DATASET).as_posix() for p in (DATASET / "products").glob("*.md")}
    checks.add("No unlisted asset, reference or submission files", on_disk == set(listed),
               {"unlisted": sorted(on_disk - set(listed)), "missing": sorted(set(listed) - on_disk),
                "product_worksheets_outside_retrieval": sorted(product_md)})

    # 4. Independent raster decode against manifest metadata.
    raster_diffs = {}
    for image in images.values():
        observed = raster(DATASET / image["file"])
        diff = {key: {"manifest": image.get(key), "observed": value} for key, value in observed.items()
                if key not in {"mode"} and image.get(key) != value}
        if observed["format"] != "PNG":
            diff["format"] = observed["format"]
        if diff:
            raster_diffs[image["id"]] = diff
    checks.add("Image dimensions, bytes, palette, edges, bounds and pixel counts", not raster_diffs,
               {"images": len(images), "differences": raster_diffs})
    submission_images = {c["id"]: c["image_id"] for c in image_cases}
    checks.add("Image submissions are byte-identical to their manifest raster",
               all(cases[c]["sha256"] == images[i]["sha256"] for c, i in submission_images.items()), submission_images)

    # 5. Reference versions: current vs superseded vs limited.
    ref_rows = []
    ref_ok = True
    for ref in refs.values():
        statuses = [(v["version"], v["status"]) for v in ref["versions"]]
        product = products.get(ref["product_id"])
        expected = [(1, "superseded"), (2, "approved")] if product else [(1, "approved")]
        ok = statuses == expected
        if product:
            diff = product["superseded_difference"]
            old = (DATASET / ref["versions"][0]["file"]).read_text(encoding="utf-8")
            new = (DATASET / ref["versions"][1]["file"]).read_text(encoding="utf-8")
            limited = (DATASET / ref["limited"]["file"]).read_text(encoding="utf-8")
            ok &= f"- {diff['field']} — {diff['old_value']}" in old
            ok &= all(f"- {k} — {v}" in new for k, v in product["specifications"].items())
            ok &= product["specifications"]["Fabric"] not in limited and "- Fabric —" not in limited
            ref_rows.append({"id": ref["id"], "sku": product["sku"], "versions": statuses,
                             "superseded_change": f"{diff['field']}: {diff['old_value']} -> {product['specifications'][diff['field']]}",
                             "limited_omits": ref["limited"]["omitted"], "consistent": ok})
        else:
            ref_rows.append({"id": ref["id"], "brand": ref["brand"], "versions": statuses, "consistent": ok})
        ref_ok &= ok
    checks.add("Approved product specifications and current/superseded references", ref_ok, ref_rows)

    # 6. Expected outcomes.
    criteria = {r["work_type"]: [c["key"] for c in r["criteria"]] for r in rubrics}
    allowed = {"met", "partial", "needs_work", "not_assessable"}
    outcome_issues = {}
    corrective_categories = {"incorrect-specification", "missing-information", "incorrect-vs-missing",
                             "brand-violation", "unsupported-claim", "defective-visual", "ambiguous-evidence"}
    for case_id, label in outcomes.items():
        case = cases[case_id]
        issues = []
        if set(label["expected_rubric_outcomes"]) != set(criteria[case["work_type"]]):
            issues.append("rubric criteria mismatch")
        if not set(label["expected_rubric_outcomes"].values()) <= allowed:
            issues.append("unknown rubric state")
        if label["submission_sha256"] != case["sha256"]:
            issues.append("submission digest mismatch")
        for pin in label["expected_reference_versions"]:
            version = next((v for v in refs[pin["id"]]["versions"] if v["version"] == pin["version"]), None)
            if not version or version["status"] != "approved":
                issues.append(f"expects non-current reference {pin}")
        if case["category"] in corrective_categories and not label["required_corrective_recommendations"]:
            issues.append("no corrective recommendation")
        if case["category"] == "correct-description" and label["required_corrective_recommendations"]:
            issues.append("forced correction on a correct case")
        if case["work_type"] == "image" and not label["unassessable_properties"]:
            issues.append("image case without unassessable properties")
        if case["work_type"] == "text":
            text = (DATASET / case["submission_file"]).read_text(encoding="utf-8")
            span = label.get("exact_submitted_span_under_review")
            if span and span not in text:
                issues.append("exact span absent")
            comparison = label.get("comparison")
            if comparison:
                spec = products[case["product_id"]]["specifications"]
                for prop, seen, approved_value in zip(comparison["property"], comparison["observed"], comparison["approved"]):
                    if seen not in text or spec.get(prop) != approved_value:
                        issues.append(f"comparison for {prop} not reproducible")
            for field in label["expected_missing_information"]:
                if f"- **{field}**" in text:
                    issues.append(f"missing field {field} present")
        if issues:
            outcome_issues[case_id] = issues
    checks.add("Expected rubric outcomes, versions, spans and corrective recommendations", not outcome_issues,
               {"cases": len(outcomes), "issues": outcome_issues})
    variant_issues = {}
    for row in variants:
        issues = []
        if set(row["expected_rubric_outcomes"]) != set(criteria["text"]):
            issues.append("rubric criteria mismatch")
        if row["submission_sha256"] != cases[row["id"]]["sha256"]:
            issues.append("submission digest differs from original")
        if row["variant"] in {"limited", "absent"} and row["expected_sufficiency"] != "missing_authoritative_knowledge":
            issues.append("unexpected sufficiency")
        if issues:
            variant_issues[f"{row['id']}/{row['variant']}"] = issues
    checks.add("Sixteen knowledge variants keep the original draft and full rubric labels",
               len(variants) == 16 and not variant_issues, variant_issues)

    # 7. Visual properties.
    visual_issues = [i["id"] for i in images.values()
                     if not (i["visible_features"] and i["visible_regions"] and i["unassessable_properties"])]
    checks.add("Independently assessable and unassessable visual properties recorded for every image",
               not visual_issues, {"missing": visual_issues, "controls": len(controls["controls"]),
                                   "control_cases": sorted({c["case"] for c in controls["controls"]})})

    # 8. Retrieval-corpus isolation: no answers in any uploadable reference.
    leak_terms = [re.compile(r"\bGAR-\d{2}\b"), re.compile(r"expected[ _](outcome|rubric|finding)", re.I),
                  re.compile(r"ground[ _]truth", re.I), re.compile(r"\b(needs_work|not_assessable)\b")]
    answer_strings = {s for label in outcomes.values() for s in (
        *label["required_corrective_recommendations"], *label["expected_incorrect_findings"],
        *label["forbidden_factual_claims"], *label["expected_abstentions"])} | {
        v["expected_behavior"] for v in variants}
    corpus = {name: (DATASET / name).read_text(encoding="utf-8") for name in listed if name.endswith(".md")
              and name.startswith(RETRIEVAL_ALLOWED_PREFIXES)}
    leaks = {name: [p.pattern for p in leak_terms if p.search(text)] + [s for s in answer_strings if s in text]
             for name, text in corpus.items()}
    leaks = {name: hits for name, hits in leaks.items() if hits}
    submissions_text = {c["submission_file"]: (DATASET / c["submission_file"]).read_text(encoding="utf-8") for c in text_cases}
    submission_leaks = {name: [p.pattern for p in leak_terms if p.search(text)] for name, text in submissions_text.items()}
    submission_leaks = {k: v for k, v in submission_leaks.items() if v}
    checks.add("Evaluation answers absent from the retrieval corpus and submissions", not leaks and not submission_leaks,
               {"retrieval_files_scanned": len(corpus), "retrieval_hits": leaks, "submission_hits": submission_leaks,
                "upload_policy": source["retrieval_upload_policy"]})
    seeder = (BACKEND / "scripts/review_eval/garment.py").read_text(encoding="utf-8")
    checks.add("Seeder never opens ground-truth or label files",
               "ground_truth" not in seeder and "expected-outcomes" not in seeder and "visual-controls" not in seeder,
               "scripts/review_eval/garment.py has no ground_truth path; labels reach only the scorer via the loader bundle")
    if capture:
        captured = read(capture)
        payload_hits = []
        primary = 0
        for result in captured["results"]:
            for request in result["requests"]:
                blob = json.dumps(request["payload"]["messages"], ensure_ascii=False)
                primary += 1
                hits = [p.pattern for p in leak_terms[:3] if p.search(blob)] + [s for s in answer_strings if s in blob]
                if hits:
                    payload_hits.append({"case": result["case"], "trial": result["trial"],
                                         "variant": result["variant"], "hits": hits})
        checks.add("Captured model payloads carry no case IDs, labels or expected answers", not payload_hits,
                   {"capture": str(capture.relative_to(BACKEND)) if capture.is_relative_to(BACKEND) else str(capture),
                    "requests_scanned": primary, "hits": payload_hits})

    # Per-image property classification.
    classes = [image_property_classes(i, products[i["product_id"]], refs[i["reference_id"]])
               for i in sorted(images.values(), key=lambda row: row["file"])]
    adjudication = {
        "visual_identity_labels": sorted(images),
        "visual_variant_verdicts": {i["id"]: i["intentional_modifications"] for i in altered},
        "visual_control_verdicts": [{"id": c["id"], "case": c["case"], "verdict": c["verdict"]} for c in controls["controls"]],
        "policy_judgment_text_labels": sorted(c for c, row in cases.items() if row["category"] in {
            "brand-violation", "unsupported-claim", "reference-conflict", "incorrect-vs-missing"}),
        "knowledge_variant_rubric_labels": sorted(f"{v['id']}/{v['variant']}" for v in variants),
        "image_rubric_labels": sorted(c["id"] for c in image_cases),
        "mechanically_verified_no_adjudication_needed": [
            "File digests, dimensions, byte sizes, palettes, edges and pixel counts",
            "Reference versions, statuses and superseded value differences",
            "Literal field values and exact spans in text submissions (GAR-05..08 comparisons, GAR-09..12 missing fields)",
        ],
    }
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(), "groq_calls": 0,
        "dataset_manifest_sha256": sha(manifest_path), "runner_config_sha256": sha(CONFIG),
        "bundle_sha256": manifest["bundle_sha256"] if manifest else None,
        "label_version": read(DATASET / "ground_truth/expected-outcomes.json")["label_version"],
        "human_approval": "Not provided. Labels are desk-authored and machine-checked only.",
        "passed": not checks.failed, "checks": checks.rows,
        "image_property_classes": classes, "labels_requiring_human_adjudication": adjudication,
    }
    write_new(output, result)
    for row in checks.rows:
        print(("PASS " if row["passed"] else "FAIL ") + row["check"])
    return 0 if result["passed"] else 1


def selected_rows(manifest: dict, with_formal_smoke: bool) -> list[dict]:
    from scripts import ai_review_eval as runner

    by_id = {case["id"]: case for case in manifest["cases"]}
    variants = {(row["id"], row["variant"]): row for row in manifest["variants"]}
    smoke = set(manifest["smoke"])
    rows = []
    if with_formal_smoke:
        rows += [runner.pending(by_id[case_id], 1, False, True) for case_id in manifest["smoke"]]
    present = {(row["case"]["id"], row["case"].get("variant", "original")) for row in rows}
    for case_id, variant, _, _ in SEVEN_CASE_BATCH:
        if (case_id, variant) in present:
            continue
        case = by_id[case_id] if variant == "original" else variants[(case_id, variant)]
        rows.append(runner.pending(case, 1, False, variant == "original" and case_id in smoke))
    return rows


EVALUATOR_KEYS = ("scoring_sha256", "suite_implementation_sha256")
SUITE_SCORERS = {"garment_score.py"}


def _evaluator_transition(old: dict, header: dict) -> dict:
    """Record a scorer-only change between a linked baseline and a new prepared run."""
    if old.get("evaluator_version") == header["evaluator_version"]:
        raise ValueError("An evaluator transition requires a new evaluator version.")
    suite = {name: {"from": old["suite_implementation_sha256"].get(name), "to": value}
             for name, value in header["suite_implementation_sha256"].items()
             if old["suite_implementation_sha256"].get(name) != value}
    if set(old["suite_implementation_sha256"]) != set(header["suite_implementation_sha256"]) or set(suite) - SUITE_SCORERS:
        raise ValueError("An evaluator transition may change only the suite scorer.")
    return {
        "from": old["evaluator_version"], "to": header["evaluator_version"],
        "scoring_sha256": {"from": old["scoring_sha256"], "to": header["scoring_sha256"]},
        "suite_scorer_sha256": suite,
        "comparison_rule": "Linked results keep their archived scores. Compare them only through separately "
                           "labeled retrospective rescoring with the new evaluator.",
    }


def _linked_evaluator_problems(run: dict) -> list[str]:
    problems = []
    for link in run.get("linked_baselines", []):
        previous = json.loads((BACKEND / link["checkpoint_path"]).read_text(encoding="utf-8"))["run"]
        same = all(previous.get(key) == run.get(key) for key in EVALUATOR_KEYS)
        transition = link.get("evaluator_transition")
        if same and transition is None:
            continue
        if (transition is None or transition["from"] != previous.get("evaluator_version")
                or transition["to"] != run.get("evaluator_version") or transition["from"] == transition["to"]
                or transition["scoring_sha256"] != {"from": previous["scoring_sha256"], "to": run["scoring_sha256"]}):
            problems.append(f"{link['id']} differs in scoring without a matching evaluator transition.")
    return problems


def prepare(run_dir: Path, with_formal_smoke: bool, link_run: Path | None = None,
            gar01_completion_candidate: bool = False, evaluator_transition: bool = False,
            evaluator: str = "v5") -> int:
    from scripts import ai_review_eval as runner
    from scripts.review_eval.acceptance import assess_smoke_gate
    from scripts.review_eval.garment import CAPABILITIES

    if gar01_completion_candidate and (not with_formal_smoke or link_run is None):
        raise ValueError("The GAR-01 completion candidate needs a linked Version B baseline.")
    if runner.models_from_process() != EXPECTED_MODELS:
        raise SystemExit(f"Process models must be {EXPECTED_MODELS}.")
    run_dir = runner.safe_file(run_dir)
    if run_dir.exists():
        raise SystemExit("Choose a new checkpoint directory.")
    config = runner.read_json(CONFIG)
    dataset = runner.safe_file(BACKEND / config["dataset"])
    args = SimpleNamespace(mode="diagnostic", offline=False, use_app_dotenv=False, prepare_only=True,
                           eligibility=None, quota_safety_buffer_percent=None, evaluator=evaluator)
    manifest = runner.load_manifest(dataset, config, args)
    runner.validate(manifest, config)
    header = runner.run_metadata(args, manifest, dataset, config, runner.digest(CONFIG))
    if gar01_completion_candidate:
        header["gar01_completion_candidate"] = True
    rows = selected_rows(manifest, with_formal_smoke)
    if link_run is not None:
        from app.ai_provider import formal_text_response_format, semantic_response_format

        previous_path = runner.safe_file(link_run / "checkpoint.json")
        previous = runner.read_json(previous_path)
        old = previous["run"]
        frozen_keys = ("source", "dataset_sha256", "bundle_sha256", "assertion_dataset_sha256",
                       "config_sha256", "scoring_sha256", "models", "suite_implementation_sha256")
        if evaluator_transition:
            # Only the declared scorer may change. Every input and suite file stays frozen.
            frozen_keys = tuple(key for key in frozen_keys if key not in EVALUATOR_KEYS)
        if not with_formal_smoke or any(old.get(key) != header.get(key) for key in frozen_keys):
            raise ValueError("A linked Version B baseline requires the same frozen suite, config, scoring and models.")
        transition = _evaluator_transition(old, header) if evaluator_transition else None
        if [(r["case"], r["trial"], r["smoke"]) for r in previous["results"]] != [
            (r["case"], r["trial"], r["smoke"]) for r in rows
        ]:
            raise ValueError("A linked Version B baseline requires the same case plan.")
        header["linked_baselines"] = [{
            "id": old["id"], "source": old["source"], "evaluator_version": old["evaluator_version"],
            "serialization_version": old["serialization_version"],
            "provider_prompt_code_sha256": old["provider_prompt_code_sha256"],
            "checkpoint_path": str(previous_path.relative_to(BACKEND)),
            "checkpoint_sha256": runner.digest(previous_path),
            **({"evaluator_transition": transition} if transition else {}),
        }]
        response_formats = {
            "primary_text": formal_text_response_format(False),
            "primary_text_with_responsibilities": formal_text_response_format(True),
            "primary_image": {"type": "json_object"},
            "semantic_text": semantic_response_format(header["models"]["text"]),
            "semantic_image": semantic_response_format(header["models"]["image"]),
        }
        header["response_format_fingerprints"] = {
            stage: hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            for stage, value in response_formats.items()
        }
    options = runner.effective_quota(config["quota"], set(header["models"].values()))
    header["quota_policy"] = {"safety_buffer_percent": options["safety_buffer_percent"],
                              "model_tokenizers": sorted(options["tokenizer_files"]),
                              "configured_quota": config["quota"]}
    header["prepared_batch"] = {
        "id": BATCH_ID + ("-with-formal-smoke" if with_formal_smoke else ""),
        "configurations": [{"case": c, "variant": v, "requirement": n, "purpose": p} for c, v, n, p in SEVEN_CASE_BATCH],
        "formal_smoke_rows_added": [r["case"]["id"] for r in rows if r["smoke"]] if with_formal_smoke else [],
        "prepared_by": "scripts.review_eval.validation_preparation prepare (no execute call)",
        "deferred_pending_checks": ["GAR-09 missing employee information", "GAR-25 correct visual",
                                    "KAI-06 isolated retest", "KAI-46 isolated retest"],
    }
    state = {"run": header, "estimate": runner.estimate(rows, config["quota"]), "results": rows,
             "blockers": ["Prepared for a separately authorized execution."], "capabilities": CAPABILITIES}
    runner.mark_pending(rows, state["blockers"][0])
    run_dir.mkdir(parents=True)
    runner.save_json(run_dir / "estimate.json", state["estimate"])
    runner.persist(run_dir, state)
    runner.reports(run_dir, state, None)
    gate = assess_smoke_gate(rows, config["targets"]["overall_score"])
    summary = {
        "run_dir": str(run_dir), "run_id": header["id"], "rows": [
            {"case": r["case"]["id"], "variant": r["case"].get("variant", "original"), "smoke": r["smoke"],
             "work_type": r["case"]["work_type"]} for r in rows],
        "checkpoint_sha256": runner.digest(run_dir / "checkpoint.json"),
        "gate_state_before_execution": {"passed": gate["passed"], "reasons": gate["reasons"]},
        "non_smoke_rows_held_by_unchanged_gate": [f"{r['case']['id']}/{r['case'].get('variant', 'original')}"
                                                  for r in rows if not r["smoke"]],
        "groq_calls": 0,
    }
    runner.save_json(run_dir / "preparation-summary.json", summary)
    print(json.dumps(summary, indent=2))
    return 0


def admission(reservations: Path, output: Path, eligibility: Path | None) -> int:
    from scripts.review_eval.quota import read_eligibility

    data = read(reservations)
    models = set(EXPECTED_MODELS.values())
    verified, reason = read_eligibility(eligibility, models) if eligibility else (None, "No current attestation supplied.")
    historical = read(BACKEND / "storage/groq-free-eligibility.json")["model_limits"]
    limits = verified or historical
    basis = "verified" if verified else "historical (PROVISIONAL)"
    buffer = 10
    rows = []
    batch = {(c, v) for c, v, _, _ in SEVEN_CASE_BATCH}
    for execution in data["executions"]:
        for request in execution["requests"]:
            after = request["after"]
            model = after["model"]
            limit = limits[model]
            total, inputs, outputs = after["total_reservation"], after["input_reservation"], after["completion_ceiling"]
            scheduling = limit["tpm"] * (100 - buffer) // 100
            if any(k in limit and r > limit[k] for k, r in (("tpm", total), ("tpd", total),
                                                             ("itpm", inputs), ("otpm", outputs))):
                state = "BLOCKED_OVERSIZED"
            elif total > scheduling:
                state = "ADMITTED_NEAR_LIMIT_SOLO_MINUTE"
            else:
                state = "ADMITTED"
            rows.append({
                "case": execution["case"], "trial": execution["trial"], "variant": execution["variant"],
                "stage": request["stage"], "model": model, "input_tokens_estimate": after["tokenized_text_and_schema"],
                "framing_allowance": after["chat_framing_allowance"], "image_tokens_estimate": after["estimated_image_input"],
                "input_reservation": inputs, "completion_reservation": outputs, "total_reservation": total,
                "tpm_limit": limit["tpm"], "headroom_tokens": limit["tpm"] - total,
                "headroom_percent": round(100 * (limit["tpm"] - total) / limit["tpm"], 2),
                "admission": state, "in_seven_case_batch": (execution["case"], execution["variant"]) in batch
                and execution["trial"] == 1,
                "in_version_b": (execution["case"], execution["variant"]) in VERSION_B and execution["trial"] == 1,
            })
    def totals(selection):
        out = {}
        for model in sorted(models):
            subset = [r for r in selection if r["model"] == model]
            reserved = sum(r["total_reservation"] for r in subset)
            out[model] = {
                "requests": len(subset), "primary": sum(r["stage"] == "primary" for r in subset),
                "semantic": sum(r["stage"] == "semantic" for r in subset), "reserved_tokens": reserved,
                "tpd": limits[model]["tpd"], "tpd_scheduling_limit": limits[model]["tpd"] * (100 - buffer) // 100,
                "minimum_rolling_days_at_tpd_schedule": -(-reserved // (limits[model]["tpd"] * (100 - buffer) // 100)) if subset else 0,
                "minimum_minutes_at_one_request_per_minute_for_near_limit": sum(
                    r["admission"] == "ADMITTED_NEAR_LIMIT_SOLO_MINUTE" for r in subset),
                "admission_counts": dict(Counter(r["admission"] for r in subset)),
            }
        all_tokens = sum(r["total_reservation"] for r in selection)
        out["evaluation_window"] = {"requests": len(selection), "reserved_tokens": all_tokens,
                                    "runner_max_calls_per_24h": 150, "runner_max_tokens_per_24h": 300000,
                                    "minimum_rolling_days_at_runner_cap": -(-all_tokens // 300000)}
        return out
    seven = [r for r in rows if r["in_seven_case_batch"]]
    version_b = [r for r in rows if r["in_version_b"]]
    version_b_summary = version_b_quota(version_b, limits, buffer, verified is not None)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(), "groq_calls": 0,
        "source": str(reservations), "limit_basis": basis, "attestation_status": reason,
        "limits_used": limits, "scheduling_buffer_percent": buffer,
        "rule": "Per request: reject when total > TPM/TPD or input > ITPM or completion > OTPM (RequestTooLarge, preflight). "
                "Requests above the 90% scheduling limit are admitted only into an otherwise empty minute window.",
        "version_b": version_b_summary,
        "all_64": totals(rows), "seven_case_batch": totals(seven), "version_b_measured": totals(version_b),
        "near_limit": [r for r in rows if r["admission"] != "ADMITTED"],
        "requests": rows,
    }
    write_new(output, result)
    print(json.dumps({k: result[k] for k in ("limit_basis", "attestation_status", "version_b")}, indent=2))
    return 0


def ledger_usage(models: set[str]) -> dict:
    """Read the runner's quota ledger without creating, pruning or locking it."""
    import sqlite3
    import time

    now = time.time()
    usage = {model: {"requests_last_24h": 0, "tokens_last_24h": 0, "tokens_last_60s": 0,
                     "oldest_24h_entry_expires_at": None} for model in models}
    if not QUOTA_LEDGER.exists():
        return {"ledger": str(QUOTA_LEDGER), "present": False, "models": usage}
    db = sqlite3.connect(f"file:{QUOTA_LEDGER.as_posix()}?mode=ro", uri=True)
    try:
        attempts = db.execute("SELECT sent_at, model, input_tokens, output_tokens FROM attempts WHERE sent_at >= ?",
                              (now - 86400,)).fetchall()
        observed = dict(db.execute("SELECT model, headers FROM rate_state").fetchall())
    finally:
        db.close()
    for sent_at, model, inputs, outputs in attempts:
        entry = usage.setdefault(model, {"requests_last_24h": 0, "tokens_last_24h": 0, "tokens_last_60s": 0,
                                         "oldest_24h_entry_expires_at": None})
        entry["requests_last_24h"] += 1
        entry["tokens_last_24h"] += inputs + outputs
        if sent_at >= now - 60:
            entry["tokens_last_60s"] += inputs + outputs
        expires = datetime.fromtimestamp(sent_at + 86400, timezone.utc).astimezone().isoformat(timespec="seconds")
        entry["oldest_24h_entry_expires_at"] = min(filter(None, (entry["oldest_24h_entry_expires_at"], expires)))
    for model, headers in observed.items():
        data = json.loads(headers)
        usage.setdefault(model, {})["last_observed_limits"] = {
            key: data[f"x-ratelimit-limit-{kind}"] for key, kind in (("tpm", "tokens"), ("rpd", "requests"))
            if f"x-ratelimit-limit-{kind}" in data}
    return {"ledger": str(QUOTA_LEDGER), "present": True, "models": usage,
            "total_requests_last_24h": len(attempts),
            "total_tokens_last_24h": sum(row[2] + row[3] for row in attempts)}


def version_b_quota(measured: list[dict], limits: dict, buffer: int, verified: bool) -> dict:
    """Ceilings for the ten Version B configurations under the runner's own admission rules.

    The mock audit measured every primary and every text-case verification request. The two image
    cases produced no verification request there, but the application can send one to the vision
    model when a finding cites a reference. Its size depends on the live primary response, so it is
    bounded by what the ledger can admit (the TPM limit), never by an assumed average.
    """
    configurations = {(r["case"], r["variant"]) for r in measured}
    image_cases = sorted({r["case"] for r in measured if r["model"] == EXPECTED_MODELS["image"]})
    image_model, text_model = EXPECTED_MODELS["image"], EXPECTED_MODELS["text"]
    conditional = [{
        "case": case, "stage": "semantic", "model": image_model, "measured": False,
        "admission": "SIZED AT RUN TIME: admitted only if its reservation is <= TPM "
                     f"({limits[image_model]['tpm']:,}); a larger request is rejected locally before sending",
        "ceiling_tokens": limits[image_model]["tpm"],
    } for case in image_cases]
    by_model = {}
    for model in (text_model, image_model):
        subset = [r for r in measured if r["model"] == model]
        extra = [c for c in conditional if c["model"] == model]
        ceiling = sum(r["total_reservation"] for r in subset) + sum(c["ceiling_tokens"] for c in extra)
        tpd_schedule = limits[model]["tpd"] * (100 - buffer) // 100
        by_model[model] = {
            "measured_requests": len(subset),
            "measured_primary": sum(r["stage"] == "primary" for r in subset),
            "measured_conditional_verification": sum(r["stage"] == "semantic" for r in subset),
            "unmeasured_conditional_verification": len(extra),
            "max_requests": len(subset) + len(extra),
            "measured_tokens": sum(r["total_reservation"] for r in subset),
            "ceiling_tokens": ceiling,
            "tpm": limits[model]["tpm"], "tpd": limits[model]["tpd"], "tpd_scheduling_limit": tpd_schedule,
            "near_limit_requests": [f"{r['case']}/{r['variant']} {r['stage']} {r['total_reservation']:,}"
                                    for r in subset if r["admission"] == "ADMITTED_NEAR_LIMIT_SOLO_MINUTE"],
            "oversized_requests": [f"{r['case']}/{r['variant']} {r['stage']}" for r in subset
                                   if r["admission"] == "BLOCKED_OVERSIZED"],
        }
    ledger = ledger_usage(set(EXPECTED_MODELS.values()))
    checks = {
        "limits_verified_by_current_attestation": verified,
        "ten_configurations_measured": len(configurations) == len(VERSION_B) and configurations == set(VERSION_B),
        "no_oversized_request": not any(m["oversized_requests"] for m in by_model.values()),
        "ceiling_within_tpd_after_ledger_usage": all(
            m["ceiling_tokens"] + ledger["models"].get(model, {}).get("tokens_last_24h", 0) <= m["tpd_scheduling_limit"]
            for model, m in by_model.items()),
        "requests_within_runner_cap_after_ledger_usage":
            sum(m["max_requests"] for m in by_model.values()) + ledger.get("total_requests_last_24h", 0) <= 150,
        "tokens_within_runner_cap_after_ledger_usage":
            sum(m["ceiling_tokens"] for m in by_model.values()) + ledger.get("total_tokens_last_24h", 0) <= 300000,
    }
    return {
        "configurations": [f"{case}/{variant}" for case, variant in VERSION_B],
        "max_requests": sum(m["max_requests"] for m in by_model.values()),
        "measured_tokens": sum(m["measured_tokens"] for m in by_model.values()),
        "ceiling_tokens": sum(m["ceiling_tokens"] for m in by_model.values()),
        "attempt_ceiling_with_retries": 3 * sum(m["max_requests"] for m in by_model.values()),
        "by_model": by_model, "unmeasured_conditional_requests": conditional,
        "expected_windows": {
            "rolling_24h_windows": 1,
            "minute_windows": "The near-limit image primaries each need an otherwise empty vision-model minute. "
                              "A text primary plus its verification exceeds the 90% TPM schedule, so verifications "
                              "normally wait up to 60 s for the primary to leave the window (below the 60 s wait budget).",
        },
        "runner_ledger": ledger,
        "console_usage_note": "The ledger records only runner traffic. Confirm in the Groq Console that today's project usage "
                              "leaves at least ceiling_tokens per model below TPD.",
        "checks": checks,
        "quota_go": all(checks.values()),
    }


def verify_checkpoint(run_dir: Path, expect_sha: str | None) -> int:
    """Prove a prepared Version B checkpoint holds only the ten authorized rows and would resume unchanged.

    Repeats every fingerprint comparison that ``run_resume`` makes, without calling it.
    """
    from scripts import ai_review_eval as runner
    from scripts.review_eval.acceptance import assess_smoke_gate

    run_dir = runner.safe_file(run_dir)
    state = runner.read_json(run_dir / "checkpoint.json")
    config = runner.read_json(CONFIG)
    dataset = runner.safe_file(BACKEND / config["dataset"])
    args = SimpleNamespace(mode="diagnostic", offline=False, use_app_dotenv=False)
    manifest = runner.load_manifest(dataset, config, args)
    run, rows = state["run"], state["results"]
    present = [(r["case"]["id"], r["case"].get("variant", "original")) for r in rows]
    checks = Checks()
    digest = runner.digest(run_dir / "checkpoint.json")
    checks.add("checkpoint SHA-256", expect_sha is None or digest == expect_sha.lower(), digest)
    checks.add("exactly the ten Version B configurations", sorted(present) == sorted(VERSION_B) and len(rows) == 10,
               [f"{c}/{v}" for c, v in present])
    checks.add("no Version A, GAR-09, GAR-25 or other configuration", set(present) <= set(VERSION_B),
               sorted(f"{c}/{v}" for c, v in set(present) - set(VERSION_B)))
    checks.add("every row is trial 1", all(r["trial"] == 1 for r in rows), [r["trial"] for r in rows])
    checks.add("formal smoke rows are exactly GAR-01..GAR-05 originals",
               sorted(r["case"]["id"] for r in rows if r["smoke"]) == sorted(FORMAL_SMOKE)
               and all(r["case"].get("variant", "original") == "original" for r in rows if r["smoke"]),
               sorted(r["case"]["id"] for r in rows if r["smoke"]))
    checks.add("formal smoke list unchanged in the dataset", tuple(manifest["smoke"]) == FORMAL_SMOKE, manifest["smoke"])
    executed = [f"{c}/{v}" for (c, v), r in zip(present, rows)
                if "actual" in r or r["evaluation"]["classification"] != "PENDING"
                or r["evaluation"]["model_review_completed"] or not r["retryable"]]
    checks.add("no row has been executed (all PENDING, retryable, no provider output)", not executed, executed)
    checks.add("only the preparation blocker is recorded", state["blockers"] == [PREPARED_BLOCKER], state["blockers"])
    checks.add("live checkpoint, diagnostic mode", run["source"] != "offline" and run["mode"] == "diagnostic",
               {"source": run["source"], "mode": run["mode"]})
    checks.add("prepared batch identity", run.get("prepared_batch", {}).get("id") == BATCH_ID + "-with-formal-smoke",
               run.get("prepared_batch", {}).get("id"))
    checks.add("prompt version matches",
               run.get("provider_prompt_code_sha256") == runner.digest(runner.PROVIDER_CODE)
               and run.get("prompt_fingerprints") == runner.prompt_fingerprints(), "provider code and prompt fingerprints")
    evaluator = runner.selected_evaluator(SimpleNamespace(
        evaluator="v6" if run.get("evaluator_version") == "kalai-review-evaluator-v6" else "v5",
    ))
    checks.add("config, dataset, models and scoring match",
               run["config_sha256"] == runner.digest(CONFIG) and run["dataset_sha256"] == runner.digest(dataset)
               and run["models"] == runner.models_from_process() == EXPECTED_MODELS
               and run["evaluator_version"] == evaluator.VERSION
               and run["scoring_sha256"] == runner.digest(Path(evaluator.__file__)),
               {"models": run["models"]})
    current = {**runner.implementation_fingerprints(), **runner.suite_fingerprints(manifest)}
    drift = sorted(key for key, value in current.items() if run.get(key) != value)
    checks.add("implementation, rubric, reference and suite fingerprints match", not drift, drift)
    checks.add("runner estimate: 10 cases, at most 20 calls",
               state["estimate"]["cases"] == 10 and state["estimate"]["calls_max"] == 20, state["estimate"])
    gate = assess_smoke_gate(rows, config["targets"]["overall_score"])
    checks.add("formal smoke gate unchanged and not yet passed", not gate["passed"], gate["reasons"])
    linked = _linked_evaluator_problems(run)
    checks.add("linked baselines share this evaluator or record an explicit transition", not linked, linked)
    result = {"run_dir": str(run_dir), "run_id": run["id"], "checkpoint_sha256": digest, "groq_calls": 0,
              "passed": not checks.failed, "checks": checks.rows}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["passed"] else 1


def _volatile(key: str) -> bool:
    """Wall-clock fields only: the creation timestamp and elapsed-time measurements."""
    return key == "created_at" or key.endswith("_ms")


def _without_volatile(value):
    if isinstance(value, dict):
        return {key: _without_volatile(item) for key, item in value.items() if not _volatile(key)}
    if isinstance(value, list):
        return [_without_volatile(item) for item in value]
    return value


def _differing_leaves(left, right, path="") -> list[str]:
    if isinstance(left, dict) and isinstance(right, dict):
        return [leaf for key in sorted(set(left) | set(right))
                for leaf in _differing_leaves(left.get(key), right.get(key), f"{path}.{key}")]
    if isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
        return [leaf for index, (a, b) in enumerate(zip(left, right))
                for leaf in _differing_leaves(a, b, f"{path}[{index}]")]
    return [] if left == right else [path or "."]


def _call_signature(call: dict) -> dict:
    return {key: call.get(key) for key in ("model", "stage", "system_prompt_sha256", "response_format_sha256",
                                           "provided_reference_ids", "input_token_reservation",
                                           "output_token_reservation")}


def history_replay(run_dir: Path, output: Path) -> int:
    """Rebuild each executed Version B case offline from its saved provider responses and read History back.

    The frozen runner discards each case database, so live History cannot be re-read. This replays the
    recorded responses, in order, through the same endpoints with a mock transport (zero Groq calls), then
    compares: (1) the replayed requests with the recorded live requests, (2) the replayed delivered review
    with the live delivered review, and (3) History (GET /api/submissions/{id}/workflow) with the replayed
    delivered review.
    """
    import shutil
    from uuid import uuid4

    import httpx

    from scripts import ai_review_eval as runner
    from scripts.review_eval import garment, pipeline

    run_dir = runner.safe_file(run_dir)
    output = runner.safe_file(output)
    if output.exists():
        raise SystemExit("Choose a new output file.")
    state = runner.read_json(run_dir / "checkpoint.json")
    if state["run"]["models"] != runner.models_from_process():
        raise SystemExit(f"Process models must match the checkpoint: {state['run']['models']}.")
    config = runner.read_json(CONFIG)
    dataset = runner.safe_file(BACKEND / config["dataset"])
    manifest = runner.load_manifest(dataset, config, SimpleNamespace(mode="diagnostic", offline=True, use_app_dotenv=False))
    quota = runner.effective_quota(config["quota"], set(state["run"]["models"].values()))
    scratch = output.parent / f"history-replay-scratch-{uuid4().hex}"
    scratch.mkdir(parents=True)
    # A placeholder, not a credential: with no ledger, execute_case routes every request to a mock transport.
    runner.configure_application(scratch, "offline-history-replay")
    cases = []
    try:
        for index, row in enumerate(state["results"]):
            label = f"{row['case']['id']}/{row['case'].get('variant', 'original')} trial {row['trial']}"
            live = row.get("actual")
            if not live:
                cases.append({"configuration": label, "status": "NOT EXECUTED"})
                continue
            recorded = [attempt for call in live.get("provider_trace", []) for attempt in call["attempts"]]
            queue = list(recorded)

            def fixture(request, queue=queue):
                if not queue:
                    raise httpx.ConnectError("The saved trace has no further response.")
                attempt = queue.pop(0)
                if attempt.get("status") is None:
                    raise httpx.ConnectError("Replayed transport error.")
                if attempt["status"] == 200 and isinstance(attempt.get("response"), str):
                    body = {"choices": [{"message": {"content": attempt["response"]},
                                         "finish_reason": attempt.get("finish_reason")}]}
                    if attempt.get("usage"):
                        body["usage"] = {"prompt_tokens": attempt["usage"]["input_tokens"],
                                         "completion_tokens": attempt["usage"]["output_tokens"]}
                    return httpx.Response(200, json=body)
                return httpx.Response(attempt["status"], json={"error": {"message": "Replayed provider error."}})

            def drive(client, case, setup, manifest, actual):
                pipeline.drive_endpoints(client, case, setup, manifest, actual)
                if not actual.get("review"):
                    return
                history = client.get(f"/api/submissions/{actual['submission']['id']}/workflow",
                                     headers=setup["headers"][1])
                actual["history_status"] = history.status_code
                actual["history"] = history.json().get("evaluations") if history.is_success else None

            folder = scratch / f"case-{index}"
            folder.mkdir()
            replay = pipeline.execute_case(row["case"], manifest, folder, runner.case_quota(state["run"], row, quota),
                                           fixture_response=fixture,
                                           drive=drive, seed=garment.seed_case)
            live_reviews, replay_reviews = live.get("review") or [], replay.get("review") or []
            live_calls = [_call_signature(call) for call in live.get("provider_trace", [])]
            replay_calls = [_call_signature(call) for call in replay.get("provider_trace", [])]
            differing = _differing_leaves(_without_volatile(live_reviews), _without_volatile(replay_reviews))
            checks = {
                "zero_network_calls": replay["performance"]["api_calls"] == 0,
                "all_saved_responses_consumed": not queue,
                "requests_match_live_requests": live_calls == replay_calls,
                "delivered_review_reproduced": bool(live_reviews) == bool(replay_reviews)
                and _without_volatile(live_reviews) == _without_volatile(replay_reviews),
                "history_readable": replay.get("history_status") == 200 if replay_reviews else None,
                "history_matches_delivered_review": replay.get("history") == replay_reviews if replay_reviews else None,
                "live_review_persisted": (live.get("persistence") or {}).get("delivered_reviews_persisted"),
            }
            decisive = [value for key, value in checks.items() if value is not None]
            cases.append({
                "configuration": label, "live_http_review": live.get("http", {}).get("review"),
                "status": "MATCH" if all(decisive) else "MISMATCH",
                "checks": checks, "differing_review_fields": differing,
                "replayed_calls": len(replay_calls), "recorded_calls": len(live_calls),
            })
            print(f"{label}: {cases[-1]['status']}", flush=True)
    finally:
        if scratch.resolve().parent == output.parent.resolve() and scratch.name.startswith("history-replay-scratch-"):
            shutil.rmtree(scratch, ignore_errors=True)
    executed = [c for c in cases if c["status"] != "NOT EXECUTED"]
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(), "groq_calls": 0,
        "run_dir": str(run_dir), "run_id": state["run"]["id"],
        "checkpoint_sha256": runner.digest(run_dir / "checkpoint.json"),
        "method": history_replay.__doc__.strip(),
        "limitation": "History is re-derived from the saved live responses in a disposable database. It is not the live "
                      "case database, which the frozen runner deletes; a MATCH shows the delivered review and History "
                      "are produced from the same persisted record for exactly the recorded model output.",
        "executed": len(executed), "matched": sum(c["status"] == "MATCH" for c in executed),
        "cases": cases,
    }
    write_new(output, result)
    print(json.dumps({k: result[k] for k in ("run_id", "executed", "matched")}, indent=2))
    return 0 if all(c["status"] == "MATCH" for c in executed) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify-dataset")
    verify.add_argument("output", type=Path)
    verify.add_argument("--capture", type=Path)
    prep = sub.add_parser("prepare")
    prep.add_argument("run_dir", type=Path)
    prep.add_argument("--with-formal-smoke", action="store_true")
    prep.add_argument("--link-run", type=Path)
    prep.add_argument("--gar01-completion-candidate", action="store_true")
    prep.add_argument("--evaluator-transition", action="store_true",
                      help="Link a baseline scored by an earlier evaluator version. Only the scorer may differ.")
    prep.add_argument("--evaluator", choices=("v5", "v6"), default="v5")
    adm = sub.add_parser("admission")
    adm.add_argument("reservations", type=Path)
    adm.add_argument("output", type=Path)
    adm.add_argument("--eligibility", type=Path)
    check = sub.add_parser("verify-checkpoint")
    check.add_argument("run_dir", type=Path)
    check.add_argument("--expect-sha256")
    replay = sub.add_parser("history-replay")
    replay.add_argument("run_dir", type=Path)
    replay.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    sys.path.insert(0, str(BACKEND))
    if args.command == "verify-dataset":
        return verify_dataset(args.output.resolve(), args.capture.resolve() if args.capture else None)
    if args.command == "prepare":
        return prepare(args.run_dir, args.with_formal_smoke, args.link_run, args.gar01_completion_candidate,
                       args.evaluator_transition, args.evaluator)
    if args.command == "verify-checkpoint":
        return verify_checkpoint(args.run_dir, args.expect_sha256)
    if args.command == "history-replay":
        return history_replay(args.run_dir, args.output)
    return admission(args.reservations.resolve(), args.output.resolve(), args.eligibility)


if __name__ == "__main__":
    raise SystemExit(main())

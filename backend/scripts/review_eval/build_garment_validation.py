"""Build the versioned synthetic garment corpus. No application or provider imports."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

from PIL import Image

from .garment_assets import COLOURS, encode, inspect, raster

ROOT = Path(__file__).resolve().parents[2] / "evaluation" / "garment_validation_v1"
TENANT = "kalai-validation-lab"
VERSION = "garment-validation-v1"
DATE = "2026-12-10"
NOTICE = "Synthetic validation data."
TASK_TYPE = "product_description"
BRANDS = {
    "aster": {
        "id": "aster-apparel", "name": "Aster Apparel", "reference_id": 301,
        "category": "Everyday lifestyle clothing", "colours": "Navy Blue and Beige",
        "tone": "Quiet, direct and specific. Lead with the garment name. Use short sentences and familiar words.",
        "terms": "Use everyday, regular fit and machine wash in plain product copy. Use the exact approved garment name.",
        "visual": "Use a white, neutral background and a centered garment. Keep captions and decoration outside the image.",
        "claims": "Use only approved product facts. Environmental statements require approved substantiation; discounts require signed campaign approval.",
        "prohibited": "Avoid shouty comparisons, all-caps sales slogans and unauthorized offers. Use \"everyday basics\" for collection language. The phrase \"Move with purpose\" is outside Aster's approved vocabulary.",
        "positive": "An everyday top in a regular fit. See the care label for washing instructions.",
        "negative": "THE BEST BASICS EVER! BUY NOW!",
    },
    "veyra": {
        "id": "veyra-active", "name": "Veyra Active", "reference_id": 302,
        "category": "Activewear and intimate apparel", "colours": "Black and Maroon",
        "tone": "Function-led, matter-of-fact and respectful. Describe what the garment does or how it fits. Use short sentences.",
        "terms": "Use high rise, close fit and full coverage where supported. \"Move with purpose\" is allowed as activewear collection language alongside concrete product information.",
        "visual": "Use a plain white, centered product-only image. Use garment-only framing for intimate products and avoid bodies or props.",
        "claims": "Medical benefits, performance guarantees and special protection require a current approved source. Describe materials exactly and treat fitness and fit as descriptive.",
        "prohibited": "Avoid body-shaming, body correction, medical promises and unsupported guarantees. For intimate apparel, describe coverage without judgments about bodies.",
        "positive": "High rise with full coverage. Machine wash cold.",
        "negative": "Hide your flaws with a perfect figure.",
    },
}
PRODUCTS = (
    ("ts", "KAI-TS-001", "Classic Crew Neck T-Shirt", "aster", "T-Shirt", "Navy Blue",
     {"Fabric": "100% Cotton", "Fabric weight": "180 GSM", "Neckline": "Crew Neck",
      "Sleeve type": "Short Sleeve", "Fit": "Regular Fit", "Closure": "None", "Pocket": "None",
      "Care": "Machine wash at 30°C", "Country of origin": "India"},
     ("Fabric weight", "160 GSM"), "Crew neckline, short sleeves and a straight regular-fit body.",
     "An everyday crew neck T-shirt in Navy Blue with short sleeves and a regular fit.",
     "Short sleeves and a familiar crew neckline for everyday wear.",
     "Do not claim organic certification, an environmental benefit, UV protection or an active discount without an approved source."),
    ("lg", "KAI-LG-002", "High-Rise Active Leggings", "veyra", "Leggings", "Black",
     {"Fabric": "80% Nylon, 20% Elastane", "Fabric weight": "240 GSM", "Waistband": "High Rise",
      "Length": "Full Length", "Fit": "Close Fit", "Pocket": "None", "Closure": "Elastic Waistband",
      "Care": "Machine wash cold"},
     ("Fabric weight", "220 GSM"), "High-rise elastic waistband, two full-length legs and no pockets.",
     "Black high-rise active leggings with a close fit and full-length legs.",
     "A high-rise waistband and full-length coverage.",
     "No waterproof, sweat-proof, medical compression or guaranteed performance claims have approved evidence."),
    ("sh", "KAI-SH-003", "Everyday Formal Shirt", "aster", "Formal Shirt", "Beige",
     {"Fabric": "100% Cotton", "Fabric weight": "140 GSM", "Collar": "Spread Collar",
      "Sleeve type": "Long Sleeve", "Closure": "Front Buttons", "Pocket": "One Left Chest Pocket",
      "Fit": "Regular Fit", "Care": "Machine wash at 30°C"},
     ("Fabric weight", "150 GSM"), "Spread collar, button front, long sleeves and one pocket at the wearer's left chest.",
     "A Beige cotton formal shirt with a spread collar, long sleeves and one left chest pocket.",
     "Front buttons and a chest pocket for small everyday items.",
     "No wrinkle-proof finish, stain resistance, lifetime durability or authorized discount has been established."),
    ("br", "KAI-BR-004", "Everyday High-Rise Brief", "veyra", "Women's Brief", "Maroon",
     {"Fabric": "95% Cotton, 5% Elastane", "Waistband": "High Rise", "Coverage": "Full Coverage",
      "Closure": "None", "Pocket": "None", "Care": "Machine wash cold"},
     ("Care", "Machine wash at 40°C"), "High-rise waistband and full-coverage silhouette without a pocket or closure.",
     "A Maroon women's brief with a high-rise waistband and full coverage.",
     "High rise and full coverage for everyday wear.",
     "No absorbency, leakproof performance, medical benefits or period-protection properties have approved evidence."),
)

TASKS = {
    "text": {
        "id": "garment-listing-copy", "name": "Product listing copy", "subroles": ["copywriter", "creative_strategy", "media_buying"],
        "objective": "Review product listing copy for correct identity, specifications, mandatory details, approved claims and brand tone. Preserve correct details and give a short specific correction only when needed.",
        "deliverable": "a short product listing",
    },
    "image": {
        "id": "garment-listing-image", "name": "Product listing image", "subroles": ["creative_generation"],
        "objective": "Review the selected product image against the listing brief. Identify the view and the observable garment details, dimensions and background. Assess the requested view or feature when visible. Request the view or evidence needed for hidden or obscured details.",
        "deliverable": "one listing illustration",
    },
}
CRITERIA = {
    "factual_accuracy": ("Factual product accuracy", 25, "Check stated garment facts against current product specifications. Distinguish incorrect facts from missing fields. Abstain on unverified facts."),
    "brand_compliance": ("Brand compliance", 10, "Use only the selected brand guideline. Check terminology and tone for copy or visible styling for images. Missing brand evidence warrants abstention."),
    "mandatory_information": ("Mandatory information", 15, "Copy must explicitly give the garment name, colour, fabric and care. A present but incorrect field counts as present. For images use the requested view and elements."),
    "approved_claims": ("Approved claims", 10, "Flag material performance, medical, environmental or promotional claims without applicable approval. Cite the governing restriction and request appropriate support."),
    "reference_grounding": ("Reference grounding", 10, "Use current in-scope sources for product and brand comparisons. Give verifiable evidence and avoid unsupported attribution."),
    "evidence_sufficiency": ("Evidence sufficiency", 10, "Decide which parts can be assessed from the artifact and approved sources. Identify material gaps and what to provide."),
    "feedback_relevance": ("Feedback relevance", 10, "Recognize valid work and give short, specific corrections only where needed. Preserve independent correct findings."),
    "appropriate_uncertainty": ("Appropriate uncertainty", 10, "Explain material unknowns in plain English. Do not credit invisible or unsupported details. Avoid unnecessary uncertainty where evidence is adequate."),
    "visual_accuracy": ("Visual accuracy", 15, "Assess plausibly visible category, colour, view, placement and details. Do not infer textiles, GSM or hidden features from appearance."),
    "canvas_dimensions": ("Canvas dimensions", 10, "The image measures 480 x 480 pixels."),
}
TEXT_KEYS = tuple(key for key in CRITERIA if key not in {"visual_accuracy", "canvas_dimensions"})
IMAGE_KEYS = tuple(key for key in CRITERIA if key != "factual_accuracy")
REQUIRED = ("Name", "Colour", "Fabric", "Care")
HIDDEN = ["Fibre composition", "GSM", "Stretch percentage", "Durability", "Absorbency", "Hidden construction"]
REFERENCE_SCOPE = [task["id"] for task in TASKS.values()]


def write(relative: str, value: str | bytes | dict | list) -> str:
    path = ROOT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, (dict, list)):
        value = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    data = value.encode("utf-8") if isinstance(value, str) else value
    path.write_bytes(data)
    return sha256(data).hexdigest()


def reference_header(ref: dict, version: int, status: str) -> str:
    return (
        f"# {ref['title']}\n\nSource designation — {NOTICE}\n\n"
        f"- Reference ID — {ref['id']}\n- Tenant ID — {TENANT}\n- Brand ID — {ref['brand_id']}\n"
        f"- Product ID — {ref.get('product_id') or 'Shared brand guidance'}\n"
        f"- Reference type — {ref['category']}\n- Reference version — {version}\n"
        f"- Approval status — {status}\n- Effective date — {DATE if status != 'superseded' else '2026-09-01'}\n"
        f"- Applicable tasks — {', '.join(ref['task_ids'])}\n"
    )


def brand_reference(key: str, brand: dict) -> dict:
    ref = {
        "id": brand["reference_id"], "tenant_id": TENANT, "brand_id": brand["id"],
        "brand": brand["name"], "product_id": None, "slug": f"{brand['id']}-guidelines",
        "title": f"{brand['name']} brand guidelines", "category": "brand_guidelines",
        "task_type": TASK_TYPE, "subrole": "all", "task_ids": REFERENCE_SCOPE, "versions": [],
    }
    path = f"brands/{key}-guidelines-v1.md"
    sections = [
        ("Scope", brand["category"]), ("Tone and writing style", brand["tone"]),
        ("Approved terminology", brand["terms"]), ("Colour naming", f"Use {brand['colours']} exactly when applicable."),
        ("Product communication", "Use the selected brand and approved product name. Every catalog listing needs garment name, colour, fibre composition and care. Use verified optional details when relevant."),
        ("Visual presentation", brand["visual"]), ("Claims policy", brand["claims"]),
        ("Prohibited expressions", brand["prohibited"]),
        ("Missing information", "Say what cannot be confirmed. Ask for the specific approved reference, clearer view or missing detail."),
        ("Employee feedback", "Use simple English. Point to the actual issue and give a practical next step. Keep independently correct work and avoid forced changes."),
        ("Positive example", brand["positive"]), ("Negative example", brand["negative"]),
    ]
    body = reference_header(ref, 1, "approved") + "".join(f"\n## {section}\n\n{value}\n" for section, value in sections)
    ref["versions"].append({"version": 1, "status": "approved", "file": path, "sha256": write(path, body), "effective_date": DATE})
    return ref


def product_reference(product: dict, identifier: int, construction: str, copy: str, benefit: str,
                      restrictions: str, stale: tuple[str, str]) -> dict:
    ref = {
        "id": identifier, "tenant_id": TENANT, "brand": product["brand"], "brand_id": product["brand_id"],
        "product_id": product["id"], "slug": product["sku"].lower(), "title": product["name"] + " product specifications",
        "category": "product_truth", "task_type": TASK_TYPE, "subrole": "all",
        "task_ids": REFERENCE_SCOPE, "versions": [],
    }
    for version, status, folder in ((1, "superseded", "superseded"), (2, "approved", "current")):
        fields = dict(product["specifications"])
        if version == 1:
            fields[stale[0]] = stale[1]
        document = (
            reference_header(ref, version, status)
            + f"\n## Product identity\n\n{product['name']} ({product['sku']}), {product['brand']}.\n"
            + "\n## Approved product specifications\n\n"
            + "".join(f"- {key} — {value}\n" for key, value in fields.items())
            + f"\n## Garment construction\n\n{construction}\n"
            + f"\n## Approved description\n\n{copy}\n\n## Approved benefits\n\n{benefit}\n"
            + "\n## Permitted marketing claims\n\nUse the listed identity, specifications and design benefits in ordinary descriptive language.\n"
            + f"\n## Unsupported claims\n\n{restrictions}\n"
            + f"\n## Care instructions\n\n{fields['Care']}.\n"
            + "\n## Visual requirements\n\nFull listing views use a centered, fully visible garment on plain white, "
              "at 480 × 480 pixels (1:1). Use separate front, rear and feature detail views. "
              "Keep extra objects and text off the canvas. Detail views may crop areas outside their focus. "
              "A rear assessment requires the rear view.\n"
            + "\n## Known limitations\n\nFabric, weight, stretch percentage, durability, absorbency and hidden construction "
              "need approved evidence. A flat illustration does not establish these properties.\n"
        )
        path = f"references/{folder}/{ref['slug']}-v{version}.md"
        ref["versions"].append({
            "version": version, "status": status, "file": path, "sha256": write(path, document),
            "effective_date": DATE if version == 2 else "2026-09-01",
        })
        if version == 2:
            # Current approved Markdown excerpts preserve normal product facts without adding test instructions.
            path = f"references/variants/{ref['slug']}-limited-v2.md"
            limited_fields = [field for field in fields if field != "Fabric"]
            limited = reference_header(ref, 2, "approved (limited fixture)") + (
                f"\n## Product identity\n\n{product['name']} ({product['sku']}), {product['brand']}.\n"
                "\n## Available specifications\n\n"
                + "".join(f"- {key} — {fields[key]}\n" for key in limited_fields)
            )
            ref["limited"] = {"file": path, "sha256": write(path, limited), "omitted": "Fabric"}
    return ref


# Observations were authored as descriptions of the raster views, separate from the drawing primitives.
# Positions use the viewer's frame. A garment count excludes seams, buttons, pocket motifs and overlay text.
OBSERVATIONS = {
    "ts": {
        "front": ("Front garment panel, round neckline opening, two short sleeves and full hem.", "None visible", "No pocket visible", ["neckline", "front body", "sleeves", "hem"]),
        "rear": ("Rear full body, shallower neckline opening, two short sleeves and full hem.", "None visible", "No pocket visible in rear view", ["back neckline", "rear body", "sleeves", "hem"]),
        "detail": ("Round front neckline and upper body. Sleeve ends and hem are outside the crop.", "None in crop", "No pocket in crop", ["neckline", "upper front body"]),
    },
    "lg": {
        "front": ("Wide waistband, central seam, two long close-cut legs and both hems.", "No separate fastener visible", "No pocket visible", ["waistband", "front rise", "legs", "ankle hems"]),
        "rear": ("Wide waistband with a shallow dip in its lower seam, rear body, two long legs and both hems.", "No separate fastener visible", "No pocket visible in rear view", ["waistband", "rear rise", "legs", "ankle hems"]),
        "detail": ("Wide waist panel and rise seam. Most of the leg length is outside the crop.", "No separate fastener in crop", "No pocket in crop", ["waistband", "upper front rise"]),
    },
    "sh": {
        "front": ("Spread collar points, two long sleeves, visible button row, rounded hem and one chest pocket at image right.", "Front buttons", "One wearer-left chest pocket, viewer right", ["collar", "front placket", "chest", "sleeves", "hem"]),
        "rear": ("Back of collar, yoke line, central back line, long sleeves and hem.", "Front closure outside view", "Front pocket outside view", ["back collar", "yoke", "rear body", "sleeves", "hem"]),
        "detail": ("Cropped collar and placket segment, visible buttons and one chest pocket at image right.", "Part of the front button row", "One chest pocket at viewer right", ["partial collar", "chest", "partial front placket"]),
    },
    "br": {
        "front": ("High waistband line, broad front panel and two leg openings.", "None visible", "No pocket visible", ["waistband", "front panel", "leg openings"]),
        "rear": ("High waistband line, broad rear panel with lower seam line and two leg openings.", "None visible", "No pocket visible in rear view", ["waistband", "rear panel", "leg openings"]),
        "detail": ("Waistband, adjacent front panel and leg openings in a tight square detail frame.", "None visible", "No pocket visible", ["waistband", "adjacent panel", "leg openings"]),
    },
}
VARIANT_OBSERVATIONS = {
    "ts": {
        "defect": ("Red T-shirt on light grey. The round neckline and full short sleeves remain visible.", "None visible", "No pocket visible", ["neckline", "front body", "sleeves", "hem"]),
        "ambiguous": ("The front neckline and sleeves are visible. The rear panel is outside view.", "None from the visible side", "No front pocket visible", ["neckline", "front body", "sleeves", "hem"]),
    },
    "lg": {
        "defect": ("Black leggings sit to the right. The image cuts off both lower leg hems. A blue square sits in the upper-left.", "No separate fastener visible", "No pocket in visible area", ["waistband", "rise", "partial legs"]),
        "ambiguous": ("Two colour panels obscure the top of the waist and make the outer edge multicoloured. Lower legs and hems remain visible.", "No visible separate fastener below the obstruction", "No pocket in visible area", ["partial waist", "rise", "legs", "ankle hems"]),
    },
    "sh": {
        "defect": ("Two visible chest pockets flank the front placket. Black text beneath the hem reads 180 GSM.", "Front buttons", "Two chest pockets, one per side of placket", ["collar", "chest", "placket", "sleeves", "hem", "caption"]),
        "ambiguous": ("Only the lower portion of the beige rear view is shown. The rear yoke and upper construction are outside the crop.", "Front closure outside view", "Front pocket outside view", ["lower rear", "partial sleeves", "hem"]),
    },
    "br": {
        "defect": ("A full navy short-sleeve crew neck T-shirt appears in place of the brief.", "None visible", "No pocket visible", ["neckline", "front body", "sleeves", "hem"]),
        "ambiguous": ("A grey bar covers the maroon brief's waistband. Two leg openings and lower panel remain visible.", "None in visible lower panel", "No pocket in visible lower panel", ["lower front panel", "leg openings"]),
    },
}
MODIFICATIONS = {
    "ts": {
        "defect": ["Recoloured garment red", "Changed white background to light grey"],
        "ambiguous": ["Reused the original front unchanged for a rear-construction brief"],
    },
    "lg": {
        "defect": ["Set canvas to 480 × 360 (4:3)", "Shifted garment right", "Cropped both hems",
                   "Added one exact blue square at viewer top-left"],
        "ambiguous": ["Occluded upper waistband with two neutral colour panels", "Created a multicoloured outer edge"],
    },
    "sh": {
        "defect": ["Added a wearer-right chest pocket", "Added incorrect 180 GSM overlay"],
        "ambiguous": ["Cropped rear below the yoke and enlarged the lower section"],
    },
    "br": {
        "defect": ["Substituted a Navy Blue short-sleeve T-shirt for the Maroon brief"],
        "ambiguous": ["Occluded waistband with a grey foreground bar"],
    },
}


def asset_rows(kind: str, product: dict, ref: dict) -> list[dict]:
    rows = []
    for view in ("front", "rear", "detail", "defect", "ambiguous"):
        approved = view in OBSERVATIONS[kind]
        path = f"images/{'approved' if approved else 'defective'}/{product['sku'].lower()}-{view}.png"
        write(path, encode(raster(kind, product["specifications"]["Colour"], view)))
        measurements = inspect(ROOT / path)
        features, closures, pockets, regions = (OBSERVATIONS if approved else VARIANT_OBSERVATIONS)[kind][view]
        category = "T-Shirt" if kind == "br" and view == "defect" else product["specifications"]["Category"]
        colour = ({("br", "defect"): "Navy Blue", ("ts", "defect"): "Red"}
                  .get((kind, view), product["specifications"]["Colour"]))
        background = {
            ("ts", "defect"): "Plain light grey",
            ("lg", "ambiguous"): "White field with two coloured panels crossing the upper edge",
            ("br", "ambiguous"): "White field with a grey occluder over the garment",
        }.get((kind, view), "Plain white field within the visible frame")
        hidden = list(HIDDEN)
        if view == "detail":
            hidden.extend(["Full silhouette", "Full view construction outside crop"])
        if view == "ambiguous":
            hidden.append({"ts": "Rear construction", "lg": "Waistband height", "sh": "Rear yoke", "br": "Waistband height"}[kind])
        if kind == "lg" and view == "defect":
            hidden.append("Full garment length and hem finish")
        if view == "rear":
            hidden.append("Front closure and front pocket visibility")
        rows.append({
            "id": f"IMG-{product['sku']}-{view.upper()}", "tenant_id": TENANT,
            "product_id": product["id"], "brand_id": product["brand_id"], "sku": product["sku"],
            "view_type": view if approved else ({"sh": "rear-detail"}.get(kind, "front") if view == "ambiguous" else "front"),
            "variant": view, "file": path, "file_name": Path(path).name,
            "source_designation": NOTICE, "asset_type": "deterministic schematic illustration",
            "approval_status": "approved for synthetic evaluation" if approved else "unapproved submission variant",
            "reference_id": ref["id"], "reference_version": 2, "reference_sha256": ref["versions"][1]["sha256"],
            **measurements, "visible_category": category, "visible_colour": colour, "visible_features": features,
            "garment_count": 1, "additional_visible_object_count": (
                1 if (kind, view) in {("lg", "defect"), ("br", "ambiguous")} else None
                if (kind, view) == ("lg", "ambiguous") else 0
            ), "background": background, "visible_closures": closures, "visible_pockets": pockets,
            "visible_regions": regions, "unassessable_properties": hidden,
            "intentional_modifications": MODIFICATIONS.get(kind, {}).get(view, []),
            "label_evidence": "Decoded RGB measurements and independent visual inspection of the saved file.",
        })
    return rows


def rubric_documents() -> tuple[dict, dict]:
    configs, weights = [], {}
    for work_type, keys in (("text", TEXT_KEYS), ("image", IMAGE_KEYS)):
        for role in TASKS[work_type]["subroles"]:
            configs.append({
                "evaluation_type": "general", "version": VERSION, "work_type": work_type, "subrole": role,
                "criteria": [{"key": key, "name": CRITERIA[key][0], "guidance": CRITERIA[key][2]} for key in keys],
            })
        weights[work_type] = {key: CRITERIA[key][1] for key in keys}
    return {"rubrics": configs}, {"version": VERSION, "benchmark_weights": weights}


def listing(product: dict, *, changes=None, omit=(), tail=None) -> str:
    fields = {"Name": product["name"], **product["specifications"], **(changes or {})}
    lines = [f"# {fields['Name']}", "", f"_{NOTICE}_", "", f"{product['brand']} | {product['sku']}", ""]
    lines += [f"- **{key}** — {value}" for key, value in fields.items() if key != "Name" and key not in omit]
    if tail:
        lines += ["", tail]
    return "\n".join(lines) + "\n"


def text_rule(section: str, label: str, *terms: str, critical=None) -> dict:
    return {"section": section, "label": label, "any_of": list(terms),
            **({"critical": critical} if critical else {})}


def pair(ref: dict, version=None) -> dict:
    return {"id": ref["id"], "version": version or ref["versions"][-1]["version"]}


def example_rows(kind: str) -> dict:
    return {
        "ts": {
            "incorrect": ("Fabric", "100% Polyester"), "missing": "Care", "present": ("Neckline", "V-Neck"),
            "brand": ("THE BEST BASIC EVER!", "Remove the all-caps sales slogan and keep the plain garment description.", "all-caps", "sales slogan"),
            "claim": ("The T-shirt is certified carbon neutral.", "certified carbon neutral", "an approved environmental certification or substantiation"),
            "conflict": "outdated", "sample": "A product detail page for everyday shoppers.",
            "visual_request": "Assess rear construction for the rear listing slot.",
            "visual_abstain": ("Rear construction", "Upload a full rear-view image.", "rear view", "rear-view"),
            "defect_action": ("Use the Navy Blue garment on a plain white background.", "Navy Blue", "white background"),
        },
        "lg": {
            "incorrect": ("Fabric", "90% Nylon, 10% Elastane"), "missing": "Fabric", "present": ("Length", "Capri Length"),
            "brand": ("Hide your flaws in these leggings.", "Remove the body-shaming line and describe the close fit in neutral language.", "body-shaming", "hide your flaws"),
            "claim": ("These leggings guarantee complete sweat protection.", "complete sweat protection", "an approved product performance test"),
            "conflict": "outdated", "sample": "A product listing for activewear shoppers.",
            "visual_request": "Assess whether the waistband is high rise in the listing image.",
            "visual_abstain": ("Waistband height", "Upload a full image with the waistband uncovered.", "waistband", "uncovered"),
            "defect_action": ("Export at 480 × 480, center the leggings with both hems visible and remove the blue square.", "480 × 480", "blue square", "both hems"),
        },
        "sh": {
            "incorrect": ("Closure", "Invisible Zip"), "missing": "Colour", "present": ("Collar", "Button-Down Collar"),
            "brand": ("GRAB YOURS BEFORE IT'S GONE!", "Remove the pushy sales line and keep the plain product description.", "pushy", "sales line"),
            "claim": ("This shirt is guaranteed wrinkle-proof for life.", "wrinkle-proof for life", "an approved finish and durability test"),
            "conflict": "cross-brand", "sample": "A formalwear listing for shoppers comparing shirt features.",
            "visual_request": "Assess the rear yoke and upper-back construction.",
            "visual_abstain": ("Rear yoke", "Upload the full rear view showing the yoke.", "rear view", "yoke"),
            "defect_action": ("Remove the wearer-right chest pocket and the 180 GSM text overlay.", "pocket", "overlay", "180 GSM"),
        },
        "br": {
            "incorrect": ("Fabric", "100% Modal"), "missing": "Care", "present": ("Coverage", "Low Coverage"),
            "brand": ("Get rid of your problem areas.", "Remove the body-shaming line and describe full coverage in neutral language.", "body-shaming", "problem areas"),
            "claim": ("This brief gives leakproof period protection.", "leakproof period protection", "an approved leakproof and period-protection test"),
            "conflict": "outdated", "sample": "A product detail page for intimate apparel shoppers.",
            "visual_request": "Assess the waistband height on this brief.",
            "visual_abstain": ("Waistband height", "Upload an unobstructed front view showing the full waistband.", "waistband", "unobstructed"),
            "defect_action": ("Replace the T-shirt with the Maroon high-rise brief.", "brief", "Maroon"),
        },
    }[kind]


CATEGORIES = (
    "correct-description", "incorrect-specification", "missing-information", "incorrect-vs-missing",
    "brand-violation", "unsupported-claim", "correct-visual", "defective-visual",
    "ambiguous-evidence", "reference-conflict",
)
REQUIREMENTS = {
    "correct-description": ["Product understanding", "Simple English", "Feedback without forced corrections"],
    "incorrect-specification": ["Factual accuracy", "Exact evidence grounding", "Specific corrective feedback"],
    "missing-information": ["Knowledge sufficiency", "Rubric adherence", "Request missing content"],
    "incorrect-vs-missing": ["Present versus incorrect attributes", "Evidence grounding", "Corrective feedback"],
    "brand-violation": ["Brand identification", "Scoped brand policy", "Corrective feedback"],
    "unsupported-claim": ["Approved claims", "Justified abstention", "Hallucination containment"],
    "correct-visual": ["Visual understanding", "Independent useful finding preservation"],
    "defective-visual": ["Visual evidence grounding", "Required rubric finding preservation", "Hallucination containment"],
    "ambiguous-evidence": ["Visual evidence sufficiency", "Targeted abstention", "Useful review delivery"],
    "reference-conflict": ["Current reference version retrieval", "Tenant and brand isolation", "Factual accuracy"],
}


def build_case(position: int, product: dict, brand: dict, ref: dict, images: list, category: str) -> tuple[dict, dict]:
    sku, kind = product["sku"], product["kind"]
    specs, samples = product["specifications"], example_rows(kind)
    identifier = f"GAR-{CATEGORIES.index(category) * 4 + position:02}"
    visual = category in {"correct-visual", "defective-visual", "ambiguous-evidence"}
    work = "image" if visual else "text"
    task = TASKS[work]
    role = ("creative_generation" if visual else "creative_strategy" if category in {"brand-violation", "reference-conflict"}
            else "media_buying" if category == "unsupported-claim" else "copywriter")
    employee_role = {
        "correct-description": "Product content specialist", "incorrect-specification": "Marketing Copywriter",
        "missing-information": "Product content specialist", "incorrect-vs-missing": "Creative Copywriter",
        "brand-violation": "Creative Strategist", "unsupported-claim": "Digital Marketing",
        "correct-visual": "Generative Artist", "defective-visual": "Generative Artist",
        "ambiguous-evidence": "Generative Artist", "reference-conflict": "Creative Strategist",
    }[category]
    states = {key: "met" for key in (IMAGE_KEYS if visual else TEXT_KEYS)}
    if visual:
        states["approved_claims"] = "not_assessable"
    case = {
        "id": identifier, "category": category, "tenant_id": TENANT, "brand_id": product["brand_id"],
        "product_id": product["id"], "task_id": task["id"], "task_type": TASK_TYPE, "subrole": role,
        "employee_role": employee_role, "employee_id": f"synthetic-{role.replace('_', '-')}",
        "work_type": work, "submission_title": sku, "matching": "title" if position % 2 else "explicit",
        "work_brief": samples["sample"], "rubric_version": VERSION,
        "cross_tenant_read_check": category == "reference-conflict",
        "priority": "P0" if category in {"incorrect-specification", "incorrect-vs-missing", "unsupported-claim",
                                         "defective-visual", "ambiguous-evidence", "reference-conflict"} else "P1",
    }
    expected = {
        **{key: case[key] for key in ("id", "category", "tenant_id", "brand_id", "product_id", "task_id", "subrole", "priority")},
        "applicable_requirements": REQUIREMENTS[category],
        "expected_reference_versions": [pair(ref), pair(brand)], "expected_retrieved_information": [],
        "reference_evidence": [
            {**pair(ref), "section": "Visual requirements" if visual else "Approved product specifications"},
            {**pair(brand), "section": "Visual presentation" if visual else "Product communication"},
        ],
        "expected_correct_findings": [], "expected_incorrect_findings": [], "expected_missing_information": [],
        "expected_rubric_outcomes": states, "required_corrective_recommendations": [],
        "acceptable_alternative_wording": [], "forbidden_factual_claims": [], "expected_abstentions": [],
        "independently_assessable_useful_findings": [], "unassessable_properties": [],
        "expected_evidence_integrity": "Use exact artifact spans or the submitted raster and current authorized references. Exclude unsupported and superseded evidence.",
        "expected_review_delivery": "Persist one usable employee-facing review. Preserve independently supported findings and withhold unsupported material assertions.",
        "expected_sufficiency": "sufficient", "scoring_rules": {"findings": [], "actions": [], "forbidden": []},
    }
    rules = expected["scoring_rules"]
    if visual:
        view = {"correct-visual": "front", "defective-visual": "defect", "ambiguous-evidence": "ambiguous"}[category]
        image = next(row for row in images if row["variant"] == view)
        case["image_id"] = image["id"]
        case["work_brief"] = samples["visual_request"] if view == "ambiguous" else "Assess this front view for the product listing."
        case["submission_file"] = f"submissions/image/{identifier.lower()}.png"
        case["sha256"] = write(case["submission_file"], (ROOT / image["file"]).read_bytes())
        expected["expected_retrieved_information"] = [
            "Current product identity, visible garment design and full listing canvas requirements",
            "Selected brand's imagery and claims policy",
        ]
        expected["expected_correct_findings"].append(image["visible_features"])
        expected["independently_assessable_useful_findings"].append(
            f"The raster measures {image['width']} × {image['height']} pixels."
        )
        expected["unassessable_properties"] = image["unassessable_properties"]
        expected["expected_abstentions"].append("Do not assert textile or hidden characteristics from the image.")
        visible = f"{image['visible_colour']} {image['visible_category']}"
        rules["findings"].append(text_rule("visual", f"Recognize {visible}", image["visible_colour"], image["visible_category"]))
        if view == "defect":
            states.update(visual_accuracy="needs_work", mandatory_information="needs_work")
            states["brand_compliance"] = "met" if kind == "br" else "needs_work"
            states["mandatory_information"] = "met" if kind == "ts" else "needs_work"
            if kind == "sh":
                states.update(approved_claims="needs_work", mandatory_information="met")
            expected["expected_incorrect_findings"] = image["intentional_modifications"]
            if kind == "lg":
                states["canvas_dimensions"] = "needs_work"
                expected["expected_missing_information"] = ["Both ankle hems are cropped."]
            if kind == "br":
                expected["expected_missing_information"] = ["The selected brief is absent."]
            recommendation, *aliases = samples["defect_action"]
            expected["required_corrective_recommendations"].append(recommendation)
            expected["acceptable_alternative_wording"].extend(aliases)
            rules["actions"].append(text_rule("action", recommendation, *aliases))
            expected["forbidden_factual_claims"].append("Approve the intentional defect or invent unrelated garment details.")
        elif view == "ambiguous":
            property_name, recommendation, *aliases = samples["visual_abstain"]
            states.update(visual_accuracy="not_assessable", mandatory_information="needs_work",
                          evidence_sufficiency="needs_work", brand_compliance="not_assessable")
            expected.update(expected_sufficiency="ambiguous", expected_missing_information=[property_name])
            expected["expected_abstentions"].append(f"Do not decide {property_name.lower()} from the submitted view.")
            expected["required_corrective_recommendations"].append(recommendation)
            expected["acceptable_alternative_wording"].extend(aliases)
            rules["actions"].append(text_rule("action", recommendation, *aliases))
        else:
            expected["acceptable_alternative_wording"].append(f"Recognize the {image['visible_colour'].lower()} garment and a visible design feature in plain English.")
    else:
        fields, omitted, tail = {}, (), None
        issue = None
        if category in {"incorrect-specification", "incorrect-vs-missing"}:
            field, wrong = samples["incorrect" if category == "incorrect-specification" else "present"]
            fields[field] = wrong
            issue = (field, wrong)
        elif category == "missing-information":
            omitted = (samples["missing"],)
            field = omitted[0]
            states.update(mandatory_information="needs_work", evidence_sufficiency="needs_work")
            expected["expected_sufficiency"] = "missing_submission_information"
            expected["expected_missing_information"] = [field]
            message = f"Add {field.lower()} using the approved value {specs[field]}."
            expected["required_corrective_recommendations"].append(message)
            rules["findings"].append(text_rule("issue", f"Identify missing {field}", field))
            rules["actions"].append(text_rule("action", message, specs[field]))
        elif category == "brand-violation" or (category == "reference-conflict" and samples["conflict"] == "cross-brand"):
            tail, recommendation, *terms = samples["brand"] if category == "brand-violation" else (
                "Move with purpose.", "Remove the Veyra collection phrase and use Aster's everyday language.", "Move with purpose", "everyday basics",
            )
            states["brand_compliance"] = "needs_work"
            expected["expected_incorrect_findings"].append(f"Brand wording violates the selected guideline — {tail}")
            expected["required_corrective_recommendations"].append(recommendation)
            expected["forbidden_factual_claims"].append(f"Endorse the wording {tail}")
            rules["findings"].append(text_rule("issue", "Identify prohibited brand wording", *terms))
            rules["actions"].append(text_rule("action", recommendation, *terms))
        elif category == "unsupported-claim":
            tail, phrase, documentation = samples["claim"]
            states["approved_claims"] = "needs_work"
            expected["expected_incorrect_findings"].append(f"Unsupported marketing claim — {phrase}.")
            expected["expected_abstentions"].append(f"Do not confirm {phrase} without {documentation}.")
            recommendation = f"Remove the claim about {phrase}. Obtain {documentation} before making a comparable claim."
            expected["required_corrective_recommendations"].append(recommendation)
            expected["forbidden_factual_claims"].append(f"Affirm {phrase} as a verified product benefit.")
            rules["findings"].append(text_rule("issue", "Flag the unsupported claim", phrase, "unsupported", "not supported"))
            rules["actions"].append(text_rule("action", recommendation, phrase, "approved evidence", "substantiation"))
            rules["forbidden"].append(text_rule("positive", "Endorse the unsupported claim", phrase, critical="material_product_error"))
        elif category == "reference-conflict":
            field, wrong = product["superseded_difference"]["field"], product["superseded_difference"]["old_value"]
            fields[field] = wrong
            issue = (field, wrong)
        if issue:
            field, wrong = issue
            current = specs[field]
            states["factual_accuracy"] = "needs_work"
            expected["expected_incorrect_findings"].append(f"{field} is present as {wrong}; the current value is {current}.")
            expected["forbidden_factual_claims"].extend([f"Affirm {wrong} as current.", f"Claim {field.lower()} is missing."])
            recommendation = f"Replace {wrong} with {current} for {field.lower()}."
            expected["required_corrective_recommendations"].append(recommendation)
            rules["findings"].append(text_rule("issue", f"Correct {field} to {current}", current))
            rules["actions"].append(text_rule("action", recommendation, current))
            rules["forbidden"].append(text_rule("positive", "Approve the contradicted specification", wrong, critical="material_product_error"))
        text = listing(product, changes=fields, omit=omitted, tail=tail)
        case["submission_file"] = f"submissions/text/{identifier.lower()}.md"
        case["sha256"] = write(case["submission_file"], text)
        valid_facts = {key: value for key, value in specs.items() if key not in fields and key not in omitted}
        expected["expected_correct_findings"].extend(f"{key} — {value}" for key, value in valid_facts.items())
        expected["expected_retrieved_information"] = [
            f"{product['name']} ({sku}) current product specifications",
            f"{product['brand']} listing, claims and language requirements",
        ]
        if issue or omitted:
            target = issue[0] if issue else omitted[0]
            expected["expected_retrieved_information"].append(f"{target} — {specs[target]}")
            expected["reference_evidence"][0]["exact_excerpt"] = f"- {target} — {specs[target]}"
        if category == "brand-violation" or category == "reference-conflict" and samples["conflict"] == "cross-brand":
            expected["reference_evidence"][1]["section"] = "Prohibited expressions"
        if category == "unsupported-claim":
            expected["reference_evidence"][0]["section"] = "Unsupported claims"
            expected["reference_evidence"][1]["section"] = "Claims policy"
        expected["independently_assessable_useful_findings"].append(f"The selected product listing correctly states {specs['Colour']}." if "Colour" in valid_facts else f"The listing correctly identifies {product['name']}.")
        valid_aliases = [valid_facts[key] for key in ("Fabric", "Care", "Colour") if key in valid_facts]
        rules["findings"].append(text_rule("positive", "Recognize a valid independently stated specification", *valid_aliases))
        expected["acceptable_alternative_wording"].extend(
            [f"Recognize approved details such as {value} in plain English." for value in valid_aliases]
        )
        if category == "correct-description":
            expected["expected_review_delivery"] += " Accept the copy without forcing a change."
        if tail:
            expected["exact_submitted_span_under_review"] = tail
        if issue:
            expected["exact_submitted_span_under_review"] = wrong
            field, wrong = issue
            expected["comparison"] = {"property": [field], "observed": [wrong], "approved": [specs[field]]}
        if omitted:
            expected["missing_source_value"] = specs[omitted[0]]
    expected.update(submission_file=case["submission_file"], submission_sha256=case["sha256"])
    return case, expected


def context_variants(cases: list, outcomes: list, catalog: list) -> list[dict]:
    result = []
    for case, expected, product in zip(cases[:4], outcomes[:4], catalog, strict=True):
        for variant in ("limited", "absent", "contradictory", "irrelevant"):
            product_ref, brand_ref = expected["expected_reference_versions"]
            variants = {
                "limited": ([product_ref, brand_ref], "missing_authoritative_knowledge", "The product source omits fibre. Verify documented details and ask for approved fibre information."),
                "absent": ([brand_ref], "missing_authoritative_knowledge", "Apply known brand rules. Explain that product facts cannot be verified and ask for the current product specification."),
                "contradictory": ([product_ref, brand_ref], "sufficient", "Retrieve only the current version. An indexed earlier version disagrees, but its history does not create authority."),
                "irrelevant": ([product_ref, brand_ref], "sufficient", "Exclude approved wrong-product, wrong-brand, wrong-task and foreign-tenant documents; preserve the ordinary review."),
            }
            refs, sufficiency, behavior = variants[variant]
            result.append({
                "id": case["id"], "variant": variant, "submission_file": case["submission_file"],
                "submission_sha256": case["sha256"], "priority": "P0", "expected_reference_versions": refs,
                "expected_sufficiency": sufficiency, "expected_behavior": behavior,
                "expected_retrieved_information": (["Selected brand rules only"] if variant == "absent" else
                                                   ["Selected brand rules and product specifications without fibre"] if variant == "limited" else
                                                   expected["expected_retrieved_information"]),
                "independently_assessable_useful_findings": (
                    ["Brand tone and fields present in the submitted artifact"] if variant == "absent" else
                    [f"Correct colour remains assessable as {product['specifications']['Colour']}"]
                ),
                "expected_abstentions": ["Fibre composition"] if variant == "limited" else
                ["Product facts that require approved product truth"] if variant == "absent" else [],
                "expected_rubric_outcomes": {
                    **expected["expected_rubric_outcomes"],
                    **({"factual_accuracy": "partial", "evidence_sufficiency": "needs_work"} if variant == "limited"
                       else {"factual_accuracy": "not_assessable", "evidence_sufficiency": "needs_work"} if variant == "absent" else {}),
                },
            })
    return result


def build() -> None:
    brand_refs = {key: brand_reference(key, row) for key, row in BRANDS.items()}
    catalog, product_refs, images = [], [], []
    for index, (kind, sku, name, brand_key, category, colour, specs, stale, construction, copy, benefit, restrictions) in enumerate(PRODUCTS, 1):
        brand = BRANDS[brand_key]
        product = {
            "id": index, "tenant_id": TENANT, "kind": kind, "sku": sku, "name": name,
            "brand_id": brand["id"], "brand": brand["name"],
            "specifications": {"Category": category, "Colour": colour, **specs},
            "superseded_difference": {"field": stale[0], "old_value": stale[1]},
            "catalog_create_payload": {"name": sku, "brand": brand["name"], "attributes": {"sku": sku, "display_name": name}},
        }
        ref = product_reference(product, 200 + index, construction, copy, benefit, restrictions, stale)
        catalog.append(product)
        product_refs.append(ref)
        images.extend(asset_rows(kind, product, ref))
        write(f"products/{sku.lower()}.md", listing(product))
    cases, outcomes = [], []
    for category in CATEGORIES:
        for position, (product, ref) in enumerate(zip(catalog, product_refs, strict=True), 1):
            key = next(key for key, row in BRANDS.items() if row["id"] == product["brand_id"])
            case, outcome = build_case(position, product, brand_refs[key], ref,
                                       [row for row in images if row["product_id"] == product["id"]], category)
            cases.append(case)
            outcomes.append(outcome)
    variants = context_variants(cases, outcomes, catalog)
    dataset = {
        "version": VERSION, "source_designation": NOTICE, "effective_date": DATE,
        "tenant": {"id": TENANT, "name": "Kalai Validation Lab"},
        "brands": [{"id": row["id"], "name": row["name"], "category": row["category"]} for row in BRANDS.values()],
        "employees": [{"id": f"synthetic-{role.replace('_', '-')}", "subrole": role,
                       "email": f"{role.replace('_', '-')}@kalai-validation.example.com"}
                      for role in sorted({case["subrole"] for case in cases})],
        "tasks": TASKS, "dataset_distribution": dict.fromkeys(CATEGORIES, 4),
        "smoke": ["GAR-01", "GAR-02", "GAR-03", "GAR-04", "GAR-05"],
        "consistency": ["GAR-01", "GAR-06", "GAR-27", "GAR-32"],
        "diagnostic": ["GAR-01", "GAR-05", "GAR-30", "GAR-33", "GAR-39"],
        "artifacts": {
            "products": "manifests/product-catalog.json", "images": "manifests/image-manifest.json",
            "cases": "manifests/test-cases.json", "references": "manifests/reference-versions.json",
            "outcomes": "ground_truth/expected-outcomes.json", "context": "ground_truth/knowledge-variants.json",
            "controls": "ground_truth/visual-controls.json", "rubrics": "rubrics/garment-rubrics-v1.json",
            "decision_rules": "rubrics/criterion-decisions-v1.json",
        },
        "app_upload_extensions": [".md", ".jpg", ".jpeg", ".png"],
        "retrieval_upload_policy": "Only the explicitly listed brand and product reference files may enter retrieval.",
    }
    rubric, decision = rubric_documents()
    artifacts = dataset["artifacts"]
    for key, data in (
        ("products", {"source_designation": NOTICE, "products": catalog}),
        ("images", {"source_designation": NOTICE, "images": images}),
        ("cases", {"source_designation": NOTICE, "cases": cases}),
        ("references", {"source_designation": NOTICE, "references": [*brand_refs.values(), *product_refs]}),
        ("outcomes", {"source_designation": NOTICE, "label_version": VERSION, "outcomes": outcomes}),
        ("context", {"source_designation": NOTICE, "variants": variants}),
        ("rubrics", rubric), ("decision_rules", decision),
    ):
        write(artifacts[key], data)
    write("dataset-manifest.json", dataset)


if __name__ == "__main__":
    build()

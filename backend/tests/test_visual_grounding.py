import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from app.evaluations import EvaluationFailure, _validate_image_draft
from app.schemas import EvaluationDraft, ImageEvaluationDraft
from app.visual_grounding import AUDIT_KEY, RasterGrounding, ground_review, parse_claims, public_review, region_box
from scripts.review_eval.pipeline import render_image
from scripts.review_eval.scoring_v1 import trace_responses


def png(draw=None, *, mode="RGB", size=(90, 90)):
    with Image.new(mode, size, "white") as image:
        if draw:
            draw(ImageDraw.Draw(image))
        output = io.BytesIO()
        image.save(output, "PNG")
        return output.getvalue()


def check(data, text, region=None, *, expected_hash=None):
    with RasterGrounding(data, expected_hash or hashlib.sha256(data).hexdigest(), 22) as raster:
        return [raster.measure(claim, "test:1", ["review_focus"]) for claim in parse_claims(text, region)]


@pytest.mark.parametrize(("text", "expected"), [
    ("The image is 90 × 90 pixels.", "supported"),
    ("The image is 60 x 90 px.", "contradicted"),
    ("The image aspect ratio is 2:2.", "supported"),
    ("The image aspect ratio is 2:3.", "contradicted"),
    ("The image aspect ratio is 0:1.", "indeterminate"),
    ("Pixel at (4, 5) is RGB(255, 255, 255).", "supported"),
    ("Pixel at (4, 5) is RGB(0, 0, 0).", "contradicted"),
    ("Pixel at (90, 0) is RGB(255, 255, 255).", "indeterminate"),
    ("Pixel at (4, 5) is RGB(999, 255, 255).", "indeterminate"),
    ("The center region is exactly uniform.", "supported"),
    ("The center region is uniformly white.", "supported"),
    ("White covers exactly 100% of the center region.", "supported"),
    ("White covers exactly 98% of the center region.", "contradicted"),
    ("White covers exactly 105% of the center region.", "indeterminate"),
    ("A red square is positioned in the bottom right.", "contradicted"),
    ("No black rectangle is visible in the center.", "supported"),
    ("The design looks premium.", "indeterminate"),
])
def test_objective_claims_and_unsupported_prose(text, expected):
    claim, = check(png(), text)
    assert claim["result"] == expected
    assert claim["criterion_keys"] == ["review_focus"]
    assert claim["asset_id"] == 22


def test_background_ambiguity_keeps_unmeasurable_claims_indeterminate():
    claims = check(png(lambda draw: draw.rectangle((33, 33, 41, 41), fill="red")),
                   "The background is a uniform light color with no other visible elements.")
    assert [(claim["type"], claim["result"]) for claim in claims] == [
        ("border_uniformity", "supported"), ("background_lightness", "indeterminate"),
        ("additional_elements", "indeterminate"),
    ]
    assert claims[0]["actual"]["whole_raster_background_color_pixels"] == 8100 - 81
    assert check(png(lambda draw: draw.point((0, 0), fill="black")),
                 "The background is uniform white.")[0]["result"] == "indeterminate"


def test_exact_templates_support_separate_components_and_negative_claim():
    data = png(lambda draw: (
        draw.rectangle((64, 64, 69, 69), fill="red"),
        draw.rectangle((76, 76, 83, 83), fill="red"),
        draw.ellipse((74, 64, 80, 70), fill="blue"),
    ))
    claim, = check(data, "Two red squares are visible in the bottom-right corner.")
    assert claim["result"] == "supported"
    assert claim["actual"]["matching_templates"] == 2
    assert check(data, "No blue circle is visible in the bottom right.")[0]["result"] == "contradicted"
    assert check(data, "A green triangle is visible in the bottom right.")[0]["result"] == "indeterminate"
    assert check(data, "The bottom right region is exactly uniform.")[0]["result"] == "contradicted"


@pytest.mark.parametrize("draw", [
    lambda d: d.ellipse((38, 38, 51, 51), fill=(247, 247, 247)),
    lambda d: (d.ellipse((35, 35, 50, 50), fill="red"), d.ellipse((42, 42, 56, 56), fill="blue")),
    lambda d: d.rectangle((26, 32, 38, 51), fill="red"),
    lambda d: d.rectangle((25, 32, 29, 51), fill="red"),
    lambda d: [d.line((x, 30, x, 59), fill=(x, x, x)) for x in range(30, 60)],
    lambda d: (d.ellipse((38, 38, 51, 51), fill="red"), d.point((40, 39), fill=(200, 0, 0))),
])
def test_difficult_nonempty_regions_remain_indeterminate(draw):
    data = png(draw)
    assert check(data, "A red circle is visible in the center.")[0]["result"] == "indeterminate"
    assert check(data, "No red circle is visible in the center.")[0]["result"] == "indeterminate"


def test_transparency_orientation_resize_hash_and_coordinates():
    text = "A red square is visible in the center."
    assert check(png(mode="RGBA"), text)[0]["result"] == "indeterminate"
    with Image.new("RGB", (93, 87), "white") as image:
        output = io.BytesIO()
        orientation = Image.Exif()
        orientation[274] = 6
        image.save(output, "JPEG", exif=orientation)
    assert check(output.getvalue(), text)[0]["result"] == "indeterminate"
    with Image.new("RGB", (90, 90), "white") as image:
        output = io.BytesIO()
        image.save(output, "JPEG")
    assert check(output.getvalue(), text)[0]["result"] == "indeterminate"
    for size, expected in [((93, 87), (31, 29, 62, 58)), ((186, 174), (62, 58, 124, 116))]:
        data = png(size=size)
        claim, = check(data, text)
        assert claim["region"]["pixel_box_half_open"] == expected
        assert claim["result"] == "contradicted"
        assert check(data, text, "top_left")[0]["result"] == "indeterminate"
        assert check(data, text, expected_hash="bad-hash")[0]["result"] == "indeterminate"
    assert region_box("invalid", 90, 90) is None
    assert region_box("top_left", 2, 2) is None
    assert check(png(size=(2000, 1200)), text)[0]["result"] == "indeterminate"


def test_existing_creative_fixture_uses_exact_dimensions_without_inferring_design_properties():
    path = Path(__file__).resolve().parents[2] / "kalai-frontend" / "src" / "assets" / "hero.png"
    with Image.open(path) as image:
        width, height = image.size
    data = path.read_bytes()
    assert check(data, f"The image is {width} x {height} pixels.")[0]["result"] == "supported"
    assert check(data, "The arrangement looks balanced.")[0]["result"] == "indeterminate"
    assert check(data, "A purple rectangle is visible in the center.")[0]["result"] == "indeterminate"


def test_dependent_guidance_and_rubric_withheld_independent_finding_preserved():
    data = png(lambda draw: draw.rectangle((65, 65, 79, 79), fill="red"))
    payload = {
        "visible_details": [
            {"id": "good", "region": "bottom_right", "detail": "A red square is visible in the bottom right."},
            {"id": "bad", "region": "center", "detail": "A red square is visible in the center."},
        ],
        "criteria": [
            {"criterion_key": "placement", "assessment": "met",
             "feedback": "A red square is visible in the bottom right.", "evidence_ids": ["good"]},
            {"criterion_key": "balance", "assessment": "met", "feedback": "Both placements work.", "evidence_ids": ["good", "bad"]},
        ],
        "strengths": [{"text": "A red square is visible in the bottom right.", "evidence_ids": ["good"]}],
        "mistakes": [{"text": "Placement needs attention.", "evidence_ids": ["bad"]}],
        "improvements": [{"text": "A red square is visible in the center.", "evidence_ids": ["good"]}],
        "reference_ids": [],
    }
    provider = ImageEvaluationDraft.model_validate(payload)
    draft, _ = _validate_image_draft(provider, [SimpleNamespace(criterion_key=row["criterion_key"])
                                                   for row in payload["criteria"]], set(), [])
    with RasterGrounding(data, hashlib.sha256(data).hexdigest()) as raster:
        result, visible, audit = ground_review(
            provider, draft, raster, criteria={"placement": "There must be a red square in the bottom right."},
        )
    assert [item["id"] for item in visible] == ["good"]
    assert result.strengths == draft.strengths
    assert result.mistakes == result.improvements == []
    assert [(item.assessment, item.evidence) for item in result.criteria] == [
        ("met", [visible[0]["detail"]]), ("not_assessable", []),
    ]
    assert len(audit["withheld_findings"]) == 3
    assert any(item["contradiction_in_finding"] for item in audit["withheld_findings"])
    assert provider.visible_details[1].id == "bad"
    assert EvaluationDraft.model_validate(draft.model_dump()).strengths
    payload["reference_ids"] = [99]
    with pytest.raises(EvaluationFailure, match="invalid_provider_output"):
        _validate_image_draft(ImageEvaluationDraft.model_validate(payload),
                              [SimpleNamespace(criterion_key=row["criterion_key"])
                               for row in payload["criteria"]], set(), [])


@pytest.mark.parametrize("run", [
    "20261209T100417311397+0530", "20261209T110637484250+0530", "20261209T115315239869+0530",
])
def test_archived_observations_remain_contradicted(run):
    results = Path(__file__).resolve().parents[1] / "storage" / "ai-review-evaluation" / run / "results.json"
    if not results.exists():
        pytest.skip("Local live archive is not shipped with the repository.")
    row = next(row for row in json.loads(results.read_text(encoding="utf-8"))["results"]
               if row["case"]["id"] == "KAI-36" and row["actual"])
    _, response = next(trace_responses(row["actual"], "primary"))
    data = render_image(row["case"]["image"])
    assert check(data, response["visible_details"][0]["detail"], "top_left")[0]["result"] == "supported"
    assert check(data, response["visible_details"][1]["detail"], "center")[0]["result"] == "contradicted"


def _deliver(data, details, *, text=None, ids=None, claim_ids=None, requirement=None, image_hash=None):
    ids = ids or [details[0]["id"]]
    text = text or details[0]["detail"]
    links = {"evidence_ids": ids}
    if claim_ids is not None:
        links["claim_ids"] = claim_ids
    provider = ImageEvaluationDraft.model_validate({
        "visible_details": details, "strengths": [{"text": text, **links}],
        "mistakes": [], "improvements": [{"text": text, **links}],
        "criteria": [{"criterion_key": "layout", "assessment": "met", "feedback": text, **links}],
    })
    draft, _ = _validate_image_draft(provider, [SimpleNamespace(criterion_key="layout")], set(), [])
    with RasterGrounding(data, image_hash or hashlib.sha256(data).hexdigest()) as raster:
        return ground_review(provider, draft, raster, criteria={"layout": requirement or text})


def _component(claim_id, **updates):
    return {"id": claim_id, "category": "measurable", "property": "visible_component",
            "value": {"shape": "rectangle", "color": "aqua"}, **updates}


@pytest.mark.parametrize(("assertion", "status"), [
    ("A second, larger solid cyan rectangle is positioned in the centre of the image.", "contradicted"),
    ("Another, smaller filled aqua rectangle is located at the middle.", "contradicted"),
    ("A cyan rectangle is visible in the upper-left corner.", "supported"),
    ("Two aqua rectangles are clearly present in the top left.", "contradicted"),
    ("A much tinier turquoise tile floats at the midpoint.", "indeterminate"),
])
def test_legacy_wording_cannot_bypass_delivery(assertion, status):
    data = png(lambda draw: draw.rectangle((6, 6, 18, 20), fill="cyan"))
    region = "top_left" if "left" in assertion else "center"
    result, visible, audit = _deliver(data, [{"id": "v1", "region": region, "detail": assertion}])
    assert audit["observations"]["v1"] == status
    assert bool(visible) == (status == "supported")
    assert bool(result.strengths) == bool(visible)
    assert (result.criteria[0].assessment == "met") == bool(visible)


@pytest.mark.parametrize("bad", [
    _component(None),
    {key: value for key, value in _component("bad").items() if key != "id"},
    _component("bad", category="subjective"),
    _component("bad", region="top_right"),
    _component("bad", image_sha256="wrong"),
    _component("bad", value={"shape": "rectangle", "color": "cyan", "count": True}),
    _component("bad", property="pixel_color", value={"x": 90, "y": 0, "rgb": [255, 255, 255]}),
    _component("bad", property="pixel_color", value={"x": 0, "y": 0, "rgb": [256, 255, 255]}),
    _component("bad", property="relative_size", value={"relation": "larger", "relative_to": "another"}),
    _component("bad", category="semantic", property="visual_identity", value={"description": "There is a pocket."}),
])
def test_bad_structured_properties_cannot_borrow_verified_evidence(bad):
    data = png(lambda draw: draw.rectangle((5, 5, 20, 19), fill="cyan"))
    text = "An aqua rectangle is visible in the upper left."
    details = [
        {"id": "v1", "region": "top_left", "detail": text, "claims": [_component("good")]},
        {"id": "v2", "region": "whole_image", "detail": "The visual property needs review.", "claims": [bad]},
    ]
    result, visible, audit = _deliver(data, details, text=text, ids=["v1", "v2"], claim_ids=["good", "bad"])
    assert [item["id"] for item in visible] == ["v1"]
    assert not result.strengths and not result.improvements
    assert result.criteria[0].assessment == "not_assessable"
    assert audit["adjudication_required"] == ["criterion:layout"]


@pytest.mark.parametrize("claim_ids", [[], ["missing"], ["good", "good"], {"id": "good"}, ["good", []]])
def test_structured_claim_references_validate_independently(claim_ids):
    data = png(lambda draw: draw.rectangle((5, 5, 20, 19), fill="cyan"))
    detail = {"id": "v1", "region": "top_left", "detail": "A cyan rectangle is visible in the top left.",
              "claims": [_component("good")]}
    result, visible, _ = _deliver(data, [detail], claim_ids=claim_ids)
    assert visible[0]["validation_status"] == "supported"
    assert result.criteria[0].assessment == "not_assessable" and not result.strengths


def test_mixed_structured_observation_keeps_independent_color_and_qualitative_impression():
    text = "The background is white, but the styling feels casual."
    data = png()
    details = [{
        "id": "v1", "region": "whole_image", "detail": text, "claims": [
            {"id": "color", "category": "measurable", "property": "border_color", "value": {"color": "white"}},
            {"id": "style", "category": "subjective", "property": "design_impression", "value": {"impression": "casual"}},
            {"id": "silhouette", "category": "semantic", "property": "visual_identity",
             "value": {"description": "The jacket has two welt pockets."}},
        ],
    }]
    result, visible, _ = _deliver(data, details, text="The background is white.", claim_ids=["color"])
    assert [row["validation_status"] for row in visible] == ["supported", "qualitative"]
    assert result.criteria[0].assessment == "met"
    assert result.criteria[0].evidence == ["The background is white."]
    assert "pocket" not in json.dumps([visible, result.model_dump()])
    mixed, _, _ = _deliver(data, details, text=text, claim_ids=["color", "style"])
    assert mixed.strengths and mixed.criteria[0].assessment == "not_assessable"
    unscoped, _, _ = _deliver(data, details, text="The background is white.")
    assert unscoped.criteria[0].assessment == "not_assessable"


def test_unrecognized_visual_restatement_blocks_even_with_good_evidence():
    good = "A cyan rectangle is visible in the top left."
    data = png(lambda draw: draw.rectangle((5, 5, 20, 19), fill="cyan"))
    detail = {"id": "v1", "region": "top_left", "detail": good, "claims": [_component("good")]}
    claim = " Another teal tile decorates the midpoint."
    result, visible, audit = _deliver(data, [detail], text=good + claim, claim_ids=["good"], requirement=good)
    assert len(visible) == 1
    assert not result.strengths and not result.improvements
    assert result.criteria[0].assessment == "not_assessable"
    assert "teal tile" not in result.model_dump_json()
    assert audit["withheld_findings"]


def test_claim_cannot_use_wrong_asset_or_duplicate_identifier():
    data = png(lambda draw: draw.rectangle((5, 5, 20, 19), fill="cyan"))
    detail = {"id": "v1", "region": "top_left", "detail": "A cyan rectangle is visible in the top left.",
              "claims": [_component("good")]}
    for details, image_hash in [([detail], "wrong"), ([detail, {**detail, "id": "v2"}], None)]:
        result, visible, _ = _deliver(data, details, claim_ids=["good"], image_hash=image_hash)
        assert not visible and not result.strengths
        assert result.criteria[0].assessment == "not_assessable"


def test_creative_advice_is_qualified_and_does_not_verify_garment_identity():
    path = Path(__file__).resolve().parents[2] / "kalai-frontend" / "src" / "assets" / "hero.png"
    data = path.read_bytes()
    assert data
    details = [
        {"id": "v1", "region": "whole_image", "detail": "The composition feels crowded."},
        {"id": "v2", "region": "center", "detail": "The jacket has two welt pockets."},
    ]
    provider = ImageEvaluationDraft.model_validate({
        "visible_details": details,
        "strengths": [{"text": details[0]["detail"], "evidence_ids": ["v1"]}],
        "improvements": [{"text": "Consider refining the spacing.", "evidence_ids": ["v1"]}],
        "mistakes": [{"text": "The central pocket needs correction.", "evidence_ids": ["v2"]}],
        "criteria": [{"criterion_key": "focus", "assessment": "met", "feedback": "The jacket has two welt pockets.",
                      "evidence_ids": ["v2"]}],
    })
    draft, _ = _validate_image_draft(provider, [SimpleNamespace(criterion_key="focus")], set(), [])
    with RasterGrounding(data, hashlib.sha256(data).hexdigest()) as raster:
        result, visible, audit = ground_review(provider, draft, raster, criteria={"focus": "Check the styling."})
    assert visible[0]["validation_status"] == "qualitative"
    assert result.improvements == ["Consider refining the spacing. (Visible details: v1)"]
    assert result.criteria[0].assessment == "not_assessable"
    assert not result.mistakes and audit["observations"]["v2"] == "indeterminate"
    assert "pocket" not in json.dumps([visible, result.model_dump()])


def test_measured_absence_can_support_a_required_correction():
    data = png()
    source = "No blue rectangle is visible in the center."
    provider = ImageEvaluationDraft.model_validate({
        "visible_details": [
            {"id": "missing", "region": "center", "detail": source},
            {"id": "background", "region": "whole_image", "detail": "The background is white."},
        ],
        "strengths": [{"text": "The background is white.", "evidence_ids": ["background"]}],
        "improvements": [{"text": "Add a blue rectangle in the center.", "evidence_ids": ["missing"]}],
        "mistakes": [{"text": source, "evidence_ids": ["missing"]}],
        "criteria": [{"criterion_key": "layout", "assessment": "needs_work", "feedback": source,
                      "evidence_ids": ["missing"]}],
    })
    draft, _ = _validate_image_draft(provider, [SimpleNamespace(criterion_key="layout")], set(), [])
    with RasterGrounding(data, hashlib.sha256(data).hexdigest()) as raster:
        result, _, _ = ground_review(
            provider, draft, raster, criteria={"layout": "There must be a blue rectangle in the center."},
        )
    assert result.criteria[0].assessment == "needs_work"
    assert len(result.mistakes) == len(result.improvements) == 1


def test_legacy_storage_is_preserved_but_unsafe_projection_is_withheld():
    phrase = "A second, larger circle appears in the center."
    stored = {
        "visual_evidence": [{"id": "v1", "detail": phrase, "region": "center"}],
        "strengths": [phrase], "guidance": [{"finding": phrase}],
        "criteria": [{"criterion_key": "layout", "assessment": "met", "feedback": phrase, "evidence": [phrase]}],
        AUDIT_KEY: {"method_version": "raster-grounding-v1", "raw_provider_response": phrase},
    }
    public, visible, historical = public_review(stored)
    assert historical and not visible and phrase not in json.dumps(public)
    assert public["criteria"][0]["assessment"] == "not_assessable"
    assert stored["criteria"][0]["assessment"] == "met"
    assert stored[AUDIT_KEY]["raw_provider_response"] == phrase
    text = {"strengths": [phrase]}
    assert public_review(text) == (text, [], False)

"""Conservative checks for the suite's single-shape PNG fixtures."""

from __future__ import annotations

import hashlib
import io
import re

from PIL import Image, ImageChops, ImageColor

from .pipeline import render_image


_SHAPES = r"circles?|squares?|triangles?|rectangles?|ovals?|stars?|objects?|shapes?"
_COLOURS = r"blue|red|green|black|white|orange|yellow|purple|pink|gray|grey|brown"
_POSITIONS = {
    "top_left": r"(?:upper|top)[ -]left",
    "top_center": r"(?:upper|top)[ -](?:cent(?:er|re)|middle)",
    "top_right": r"(?:upper|top)[ -]right",
    "middle_left": r"(?:middle|cent(?:er|re))[ -]left",
    "center": r"(?:cent(?:er|re)|middle)",
    "middle_right": r"(?:middle|cent(?:er|re))[ -]right",
    "bottom_left": r"(?:lower|bottom)[ -]left",
    "bottom_center": r"(?:lower|bottom)[ -](?:cent(?:er|re)|middle)",
    "bottom_right": r"(?:lower|bottom)[ -]right",
}
_COUNTS = {"zero": 0, "one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_HEDGED = re.compile(r"\b(?:may|might|could|appears?|seems?|possibly|perhaps|unclear)\b")
_ABSENT = re.compile(r"\b(?:no|without|not visible|not present|cannot see)\b")
_EXTRA = re.compile(r"\b(?:another|additional|second|third|extra|multiple)\b")
_ATTRIBUTE = re.compile(r"\b(?:outline|outlined|gradient|patterned|striped|textured|shadow|transparent|glossy|"
                        r"matte|wooden|metallic|waterproof|fabric|diameter|cm|inches|pixel|px|"
                        r"dotted|raised|embossed|shiny|dimensional)\b")
_ASSERTION = re.compile(r"\b(?:is|are|has|have|shows?|contains?|visible|present|located|positioned|background)\b")
_ACTION = re.compile(r"^(?:please\s+)?(?:add|remove|move|change|replace|use|keep|retain|provide|ask|"
                     r"verify|confirm|increase|reduce|adjust|ensure)\b")


def _region(text: str) -> str | None:
    for name, pattern in sorted(_POSITIONS.items(), key=lambda item: item[0] == "center"):
        if re.search(rf"\b{pattern}\b", text):
            return name
    return None


def _ground_truth(spec: dict, artifact: dict) -> dict | None:
    if (spec.get("format") != "png" or spec.get("shape") not in {"circle", "square", "triangle"}
            or spec.get("region") not in {"top_left", "center", "bottom_right"}):
        return None
    data = render_image(spec)
    if artifact.get("sha256") != hashlib.sha256(data).hexdigest():
        return None
    image = Image.open(io.BytesIO(data)).convert("RGB")
    background = ImageColor.getrgb(spec["background"])
    box = ImageChops.difference(image, Image.new("RGB", image.size, background)).getbbox()
    return {
        "count": int(box is not None),
        "shape": spec["shape"] if box else None,
        "color": spec["color"].casefold() if box else None,
        "region": spec["region"] if box else None,
        "background": spec["background"].casefold(),
    }


def _check_observation(text: str, region: str | None, expected: dict) -> str:
    text = text.casefold().replace("‑", "-")
    if _HEDGED.search(text):
        return "uncertain"
    if re.search(r"\b(?:no contrast|no visible (?:shape|object)|uniformly black)\b", text):
        return "supported" if not expected["count"] else "contradicted"
    if "background" in text and not re.search(rf"\b(?:{_SHAPES})\b", text):
        colour = re.search(rf"\b({_COLOURS})\b", text)
        if _ATTRIBUTE.search(text) or not colour:
            return "uncertain"
        return "supported" if colour[1] == expected["background"] else "contradicted"
    shape = re.search(rf"\b({_SHAPES})\b", text)
    if not shape:
        return "uncertain"
    explicit_region = _region(text)
    if region == "whole_image":
        region = None
    if explicit_region and region and explicit_region != region:
        return "contradicted"
    shape_name = shape[1].removesuffix("s")
    colour = re.search(rf"\b({_COLOURS})\b", text[:shape.end()]) or re.match(
        rf"\s+(?:is\s+)?(?:solid\s+)?({_COLOURS})\b", text[shape.end():],
    )
    count_match = re.search(rf"\b({'|'.join(_COUNTS)}|\d+)\b", text[:shape.start()])
    count = None
    if count_match:
        count = int(count_match[1]) if count_match[1].isdigit() else _COUNTS[count_match[1]]
    if _EXTRA.search(text) or (count is None and shape[1].endswith("s") and not _ABSENT.search(text)):
        return "contradicted"
    if count is not None and count > expected["count"]:
        return "contradicted"
    if count and _ABSENT.search(text):
        return "uncertain"
    match = (
        bool(expected["count"]) and shape_name in {expected["shape"], "object", "shape"}
        and (not colour or colour[1] == expected["color"])
        and (not (explicit_region or region) or (explicit_region or region) == expected["region"])
    )
    if _ABSENT.search(text) or count == 0:
        match = not match
    if not match:
        return "contradicted"
    if _ATTRIBUTE.search(text) or re.search(r"\b(?:and|or|but)\b", text):
        return "uncertain"
    return "supported"


def audit_visual(case: dict, review: dict, primary: dict) -> dict:
    snapshot = review.get("evaluation_context_snapshot") or {}
    expected = _ground_truth(case["image"], snapshot.get("primary_artifact") or {})
    if expected is None:
        return {"state": "adjudication_required", "findings": [], "reason": "Unverified fixture identity or unsupported fixture generator."}
    result = review["result"]
    observed = {
        (item["detail"], item["region"]) for item in review.get("visual_evidence", [])
    } | {
        (item["detail"], item["region"]) for item in primary.get("visible_details", [])
        if isinstance(item, dict) and isinstance(item.get("detail"), str) and isinstance(item.get("region"), str)
    }
    feedback = [*result["strengths"], *result["mistakes"], *result["improvements"],
                *(item["feedback"] for item in result["criteria"])]
    for item in feedback:
        item = re.sub(r"\s*\(Visible details: [^)]*\)", "", item)
        for sentence in re.split(r"(?<=[.!?])\s+", item):
            if (_ASSERTION.search(sentence.casefold()) and not _ACTION.search(sentence.casefold())
                    and re.search(rf"\b(?:{_SHAPES}|{_COLOURS}|background)\b", sentence, re.I)):
                observed.add((sentence, None))
    findings = [{"text": text, "region": region, "state": _check_observation(text, region, expected)}
                for text, region in sorted(observed, key=lambda item: (item[0], item[1] or ""))]
    states = {item["state"] for item in findings}
    state = ("contradicted" if "contradicted" in states else "adjudication_required"
             if "uncertain" in states or not findings else "supported")
    return {"state": state, "findings": findings, "expected_visible_scene": expected}

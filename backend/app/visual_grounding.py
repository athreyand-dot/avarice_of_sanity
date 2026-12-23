"""Bounded measurements of the submitted raster, independent of model and rubric claims."""

from __future__ import annotations

import hashlib
import io
import math
import re
import time
import unicodedata
from collections import deque
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageColor, ImageDraw, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.schemas import DeliveredEvaluationDraft, EvaluationDraft, ImageEvaluationDraft, ResponsibilityEvidence

METHOD_VERSION = "raster-grounding-v2"
AUDIT_KEY = "_visual_grounding_audit"
MAX_PIXELS = 2_097_152
MAX_COMPONENT_PIXELS = 262_144
MAX_COLORS = 16
MAX_COMPONENTS = 64
MAX_CLAIMS = 96
MIN_COMPONENT_CHANNEL_CONTRAST = 32
WITHHELD_FINDING = "This finding needs human review because the image evidence could not establish it."
WITHHELD_NOTICE = "Some details could not be verified. Findings that need human review are marked below."

REGIONS = (
    ("top_left", "top_center", "top_right"),
    ("middle_left", "center", "middle_right"),
    ("bottom_left", "bottom_center", "bottom_right"),
)
REGION_ALIASES = {
    **{name.replace("_", " "): name for row in REGIONS for name in row},
    "upper left": "top_left", "upper right": "top_right", "lower left": "bottom_left",
    "lower right": "bottom_right", "upper center": "top_center", "lower center": "bottom_center",
    "top middle": "top_center", "bottom middle": "bottom_center",
    "middle": "center", "centre": "center", "whole image": "whole_image",
}
_REGION_WORDS = "|".join(sorted(REGION_ALIASES, key=len, reverse=True))
COLORS = frozenset("black white blue red green yellow orange purple pink gray brown cyan magenta".split())
SHAPES = frozenset("circle ellipse square rectangle shape object".split())
_COLOR = "|".join(sorted(COLORS))
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_OBJECT = re.compile(
    rf"^(?:(?:there (?:is|are)(?: also)?|(?:the )?image (?:contains|shows|has)) )?"
    rf"(?P<count>a|an|the|no|another|single|one|two|three|four|five|[0-9]{{1,2}}) "
    rf"(?P<modifiers>(?:(?:first|second|third|additional|extra|solid|filled|larger|smaller|required) )*)"
    rf"(?:(?P<color>{_COLOR}) )?(?P<shape>circle|ellipse|square|rectangle|shape|object)(?P<plural>s?)"
    rf"(?: (?:is|are))?(?: clearly)?(?: (?:visible|present|positioned|located|shown))?"
    rf"(?: (?:in|at) (?:the )?(?P<region>{_REGION_WORDS})(?: corner| area| region)?(?: of the image)?)?"
    rf"(?: as required)?$"
)
_REGION_PROPERTY = re.compile(
    rf"^(?:the )?(?:(?P<region>{_REGION_WORDS}) (?:region|area)|(?P<whole>the entire image|entire image|image)) "
    rf"is (?P<uniform>uniform(?:ly)? |solid )?(?P<color>{_COLOR})$"
)
_UNIFORM_REGION = re.compile(
    rf"^(?:the )?(?P<region>{_REGION_WORDS})(?: region| area)? is (?P<exact>exactly )?uniform$"
)
_REGION_COVERAGE = re.compile(
    rf"^(?P<color>{_COLOR}) covers exactly (?P<percent>[0-9]{{1,3}})% of the "
    rf"(?P<region>{_REGION_WORDS})(?: region| area)?$"
)
_SIZE = re.compile(r"^(?:the )?(?:image|canvas) (?:measures|is) ([0-9]{1,6})\s*[x×]\s*([0-9]{1,6}) (?:pixels|px)$")
_RATIO = re.compile(r"^(?:the )?(?:image |canvas )?aspect ratio is ([0-9]{1,6})\s*:\s*([0-9]{1,6})$")
_PIXEL = re.compile(r"^(?:the )?pixel at \(([0-9]{1,6}),\s*([0-9]{1,6})\) is rgb\(([0-9]{1,3}),\s*([0-9]{1,3}),\s*([0-9]{1,3})\)$")
_BACKGROUND = re.compile(
    rf"^(?:the )?background is (?:a )?(?P<uniform>uniform(?:ly)? |solid )?(?:plain )?"
    rf"(?P<color>{_COLOR}|light|dark)(?: colou?r)?(?P<other> with no other visible elements)?$"
)
_CLAUSE = re.compile(r";\s*|(?<=[.!?])\s+|,?\s+(?:but|however|and (?=(?:the |a |an |there )))\s*", re.I)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}\Z")

# Only these expressions can be delivered as advisory impressions. They
# contain no count, presence, identity, location, product or compliance claim.
IMPRESSIONS = {
    "balanced": "The composition looks balanced.",
    "crowded": "The composition feels crowded.",
    "unbalanced": "The composition feels unbalanced.",
    "clean": "The composition looks clean.",
    "cohesive": "The palette feels cohesive.",
    "distracting": "The palette feels distracting.",
    "clear": "The visual hierarchy feels clear.",
    "unclear": "The visual hierarchy feels unclear.",
    "formal": "The styling feels formal.",
    "casual": "The styling feels casual.",
    "polished": "The design looks polished.",
    "premium": "The design looks premium.",
}
_IMPRESSION_ALIASES = {
    **{text.casefold().rstrip("."): key for key, text in IMPRESSIONS.items()},
    "the arrangement looks balanced": "balanced",
    "the layout looks balanced": "balanced",
}
_ABSTENTIONS = {
    "this image cannot verify this criterion",
    "the image does not provide enough evidence to assess this criterion",
    "this criterion cannot be assessed from the image",
}
_ADVICE = {
    "consider clarifying the focal point": {"unclear", "crowded"},
    "consider simplifying the composition": {"crowded", "unbalanced"},
    "consider increasing visual contrast": {"unclear"},
    "consider refining the spacing": {"crowded", "unbalanced"},
    "consider a more cohesive palette": {"distracting"},
    "consider simplifying the styling": {"formal", "casual"},
}


@dataclass(frozen=True)
class Claim:
    kind: str
    region: str | None = None
    expected: dict[str, Any] | None = None
    reason: str | None = None


class StructuredClaim(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: str = Field(max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    category: str
    property: str
    value: dict[str, Any]
    region: str | None = None
    image_sha256: str | None = None


def _normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold()
    value = re.sub(r"(?<=[a-z])[-‐](?=[a-z])|[‐‑‒–—,]", " ", value)
    aliases = {"grey": "gray", "aqua": "cyan", "fuchsia": "magenta"}
    value = re.sub(r"\b(?:grey|aqua|fuchsia)\b", lambda match: aliases[match[0]], value)
    value = re.sub(r"\b(?:oval|ovals)\b", lambda match: "ellipse" + ("s" if match[0].endswith("s") else ""), value)
    value = re.sub(r"\bcentre\b", "center", value)
    return " ".join(value.strip(" .!?").split())


def parse_claims(text: str, region: str | None = None) -> list[Claim]:
    """Recognize bounded statements. Every other assertion stays indeterminate."""
    value = _normalize(text)
    # Coordinate punctuation and numeric separators are significant.
    coordinates = text.strip(" .!?").casefold()
    if found := _SIZE.fullmatch(coordinates):
        return [Claim("dimensions", expected={"width": int(found[1]), "height": int(found[2])})]
    if found := _RATIO.fullmatch(coordinates):
        return [Claim("aspect_ratio", expected={"width": int(found[1]), "height": int(found[2])})]
    if found := _PIXEL.fullmatch(coordinates):
        x, y, *rgb = map(int, found.groups())
        return [Claim("pixel_color", expected={"x": x, "y": y, "rgb": rgb})]
    if value == "the image border is uniform" and region in {None, "whole_image"}:
        return [Claim("border_uniformity", "whole_image", {"uniform": True})]
    if found := _BACKGROUND.fullmatch(value):
        if region not in {None, "whole_image"}:
            return [Claim("unresolved", reason="A background assertion must use the whole image.")]
        output = [Claim("border_uniformity", "whole_image", {"uniform": True})] if found["uniform"] else []
        if found["color"] in {"light", "dark"}:
            output.append(Claim("background_lightness", reason="Qualitative lightness has no calibrated threshold."))
        else:
            output.append(Claim("border_color", "whole_image", {"color": found["color"]}))
        if found["other"]:
            output.append(Claim("additional_elements", reason="The statement does not name a measurable class or region."))
        return output
    if found := _REGION_PROPERTY.fullmatch(value):
        named = REGION_ALIASES[found["region"]] if found["region"] else "whole_image"
        if region and region != named:
            return [Claim("unresolved", reason="The stated and supplied regions differ.")]
        return [Claim("region_color", named, {"color": found["color"], "uniform": bool(found["uniform"])})]
    if found := _UNIFORM_REGION.fullmatch(value):
        named = REGION_ALIASES[found["region"]]
        if not region or region == named:
            return [Claim("region_uniformity", named, {"exact": bool(found["exact"])})]
    if found := _REGION_COVERAGE.fullmatch(value):
        named = REGION_ALIASES[found["region"]]
        if not region or region == named:
            return [Claim("region_color_coverage", named, {"color": found["color"], "percent": int(found["percent"])})]
    if found := _OBJECT.fullmatch(value):
        named = REGION_ALIASES.get(found["region"]) if found["region"] else region
        if not named or (region and region != named):
            return [Claim("unresolved", reason="A consistent explicit visual region is required.")]
        word = found["count"]
        count = int(word) if word.isdecimal() else _NUMBERS.get(word, {"no": 0, "single": 1}.get(word))
        modifiers = set(found["modifiers"].split())
        claims = [Claim("visible_component", named, {"color": found["color"], "shape": found["shape"], "count": count})]
        if word == "another" or modifiers & {"first", "second", "third", "additional", "extra"} or (
            count is None and found["plural"]
        ):
            claims.append(Claim("object_ordinal", named, reason="The phrasing implies additional instances."))
        if modifiers & {"larger", "smaller"}:
            claims.append(Claim("relative_size", named, reason="The comparison target is unspecified."))
        return claims
    if value in _IMPRESSION_ALIASES:
        return [Claim("design_impression", expected={"impression": _IMPRESSION_ALIASES[value]})]
    if len(parts := _CLAUSE.split(text)) > 1:
        return [claim for part in parts for claim in parse_claims(part, region)]
    return [Claim("unresolved", reason="The wording does not identify a supported measurable property.")]


def region_box(region: str, width: int, height: int) -> dict | None:
    """Resolve the provider's grid against the original decoded raster."""
    if region == "whole_image":
        row, column, cells = 0, 0, 1
    else:
        found = next(((y, x) for y, names in enumerate(REGIONS) for x, name in enumerate(names) if name == region), None)
        if not found:
            return None
        row, column = found
        cells = 3
    box = (column * width // cells, row * height // cells,
           (column + 1) * width // cells, (row + 1) * height // cells)
    if box[0] >= box[2] or box[1] >= box[3]:
        return None
    return {"coordinate_system": "encoded_raster_top_left", "region": region,
            "pixel_box_half_open": box, "normalized_grid": (column / cells, row / cells,
                                                            (column + 1) / cells, (row + 1) / cells)}


def _rgb(name: str) -> tuple[int, int, int]:
    return ImageColor.getrgb(name)


def _border_extrema(image: Image.Image) -> tuple:
    w, h = image.size
    bounds = ((0, 0, w, 1), (0, h - 1, w, h), (0, 0, 1, h), (w - 1, 0, w, h))
    samples = [image.crop(box).getextrema() for box in bounds]
    return tuple((min(edge[i][0] for edge in samples), max(edge[i][1] for edge in samples)) for i in range(3))


def _matching_templates(image: Image.Image, box: tuple[int, int, int, int], color: tuple) -> list[str]:
    with image.crop(box) as fragment:
        w, h = fragment.size
        if w < 3 or h < 3:
            return []
        actual = bytes(pixel == color for pixel in fragment.getdata())
        shapes = ["rectangle", "square"] if w == h else ["rectangle"]
        if all(actual):
            return shapes
        with Image.new("L", fragment.size) as template:
            ImageDraw.Draw(template).ellipse((0, 0, w - 1, h - 1), fill=1)
            if template.tobytes() == actual:
                return ["ellipse", "circle"] if w == h else ["ellipse"]
        return []


def _components(image: Image.Image, background: tuple) -> list[dict] | None:
    w, h = image.size
    if w * h > MAX_COMPONENT_PIXELS:
        return None
    mask = bytearray(pixel != background for pixel in image.getdata())
    found = []
    for seed, foreground in enumerate(mask):
        if not foreground:
            continue
        if len(found) >= MAX_COMPONENTS:
            return None
        x, y = seed % w, seed // w
        left = right = x
        top = bottom = y
        color = image.getpixel((x, y))
        uniform = True
        size = 0
        mask[seed] = 0
        queue = deque([seed])
        while queue:
            index = queue.popleft()
            x, y = index % w, index // w
            size += 1
            uniform = uniform and image.getpixel((x, y)) == color
            left, right, top, bottom = min(left, x), max(right, x), min(top, y), max(bottom, y)
            for neighbor in (index - 1 if x else -1, index + 1 if x + 1 < w else -1,
                             index - w if y else -1, index + w if y + 1 < h else -1):
                if neighbor >= 0 and mask[neighbor]:
                    mask[neighbor] = 0
                    queue.append(neighbor)
        box = (left, top, right + 1, bottom + 1)
        clipped = left == 0 or top == 0 or right + 1 == w or bottom + 1 == h
        contrast = max(abs(channel - base) for channel, base in zip(color, background))
        shapes = (
            _matching_templates(image, box, color)
            if uniform and not clipped and contrast >= MIN_COMPONENT_CHANNEL_CONTRAST
            else []
        )
        found.append({"rgb": color, "pixels": size, "box": box, "shapes": shapes, "touches_region_edge": clipped})
    return found


class RasterGrounding:
    """Decode once for the bounded check. Image bytes sent to the provider are untouched."""

    def __init__(self, data: bytes, expected_sha256: str, asset_id: int | None = None):
        self.data = data
        self.asset_id = asset_id
        self.sha256 = hashlib.sha256(data).hexdigest()
        self.expected_sha256 = expected_sha256
        self.image = None
        self.reason = "Image could not be decoded."
        self.decodable = False
        self.supported_frame = False
        self.flat = False
        self.background = None
        self.border = None
        self.image_metrics: dict = {}
        self.decode_ms = 0.0
        self.preprocessing_ms = 0.0
        self.count = 0
        self.component_pixels_remaining = MAX_COMPONENT_PIXELS
        self._measurements: dict = {}

    def __enter__(self):
        if self.sha256 != self.expected_sha256:
            self.reason = "Image hash does not match the evaluated asset."
            return self
        start = time.perf_counter()
        try:
            self.image = Image.open(io.BytesIO(self.data))
            image = self.image
            self.image_metrics = {"width": image.width, "height": image.height, "format": image.format,
                                  "mode": image.mode, "orientation": image.getexif().get(274, 1)}
            if image.width * image.height > MAX_PIXELS:
                self.reason = "Image exceeds the local measurement pixel budget."
                return self
            if self.image_metrics["orientation"] != 1 or getattr(image, "n_frames", 1) != 1:
                self.reason = "Oriented or animated images have no verified provider coordinate frame."
                return self
            image.load()
            self.decodable = True
            self.supported_frame = image.mode == "RGB" and not any(
                key in image.info for key in ("icc_profile", "transparency")
            )
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return self
        finally:
            self.decode_ms = (time.perf_counter() - start) * 1000
        if not self.supported_frame:
            self.reason = "The colour frame is transparent, profiled, or outside plain RGB."
            return self
        start = time.perf_counter()
        if image.format == "PNG":
            palette = image.getcolors(MAX_COLORS)
            self.border = _border_extrema(image)
            self.flat = palette is not None and all(low == high for low, high in self.border)
            if self.flat:
                self.background = tuple(low for low, _ in self.border)
        self.preprocessing_ms = (time.perf_counter() - start) * 1000
        return self

    def __exit__(self, *_args):
        if self.image is not None:
            self.image.close()

    def _region_stats(self, region: dict, *, components: bool = False) -> dict:
        box = region["pixel_box_half_open"]
        key = (box, components)
        if key in self._measurements:
            return self._measurements[key]
        original_box = (0, 0, self.image.width, self.image.height)
        region_image = nullcontext(self.image) if box == original_box else self.image.crop(box)
        with region_image as crop:
            palette = crop.getcolors(MAX_COLORS)
            result = {"pixel_count": crop.width * crop.height, "channel_extrema": crop.getextrema(),
                      "color_counts": sorted(palette, reverse=True) if palette else None}
            if components and self.flat:
                is_background = result["channel_extrema"] == tuple((c, c) for c in self.background)
                if is_background:
                    result["components"] = []
                elif result["pixel_count"] <= self.component_pixels_remaining:
                    self.component_pixels_remaining -= result["pixel_count"]
                    result["components"] = _components(crop, self.background)
                else:
                    result["components"] = None
        self._measurements[key] = result
        return result

    def _measure(self, claim: Claim, region: dict | None) -> tuple[str, str, dict, str]:
        expected = claim.expected or {}
        if not self.decodable:
            return "indeterminate", "none", self.image_metrics, self.reason
        image = self.image
        if claim.kind == "dimensions":
            actual = {"width": image.width, "height": image.height}
            return self._compare(actual == expected, "decoded_dimensions", actual)
        if claim.kind == "aspect_ratio":
            x, y = expected["width"], expected["height"]
            if not x or not y:
                return "indeterminate", "decoded_dimensions", {}, "The stated ratio must be positive."
            divisor = math.gcd(image.width, image.height)
            return self._compare(image.width * y == image.height * x, "exact_integer_ratio",
                                 {"ratio": [image.width // divisor, image.height // divisor]})
        if not self.supported_frame:
            return "indeterminate", "none", self.image_metrics, self.reason
        if claim.kind == "pixel_color":
            x, y, rgb = expected["x"], expected["y"], expected["rgb"]
            if not (0 <= x < image.width and 0 <= y < image.height and all(0 <= c <= 255 for c in rgb)):
                return "indeterminate", "exact_rgb_pixel", {}, "Pixel coordinates or channels are out of range."
            actual = image.getpixel((x, y))
            return self._compare(tuple(rgb) == actual, "exact_rgb_pixel", {"rgb": actual})
        if not region:
            return "indeterminate", "none", {}, claim.reason or "The claimed region could not be resolved."
        if claim.kind in {"border_uniformity", "border_color"} and self.border is not None:
            uniform = all(lo == hi for lo, hi in self.border)
            actual = {"border_channel_extrema": self.border,
                      "whole_raster_background_color_pixels": (
                          next((count for count, rgb in image.getcolors(MAX_COLORS) if rgb == self.background), None)
                          if self.flat else None)}
            if not uniform:
                return "indeterminate", "exact_png_border", actual, "A nonuniform border cannot identify the background."
            if claim.kind == "border_color" and (
                not self.flat or expected["color"] not in {"black", "white"}
                or _rgb(expected["color"]) != self.background
            ):
                return "indeterminate", "exact_png_border", actual, "A border sample alone cannot disprove semantic background colour."
            return self._compare(True, "exact_png_border", actual,
                                 "Measures border uniformity and matching raster pixels only.")
        if claim.kind == "region_uniformity":
            actual = self._region_stats(region)
            if image.format == "PNG" and (self.flat or expected["exact"]):
                return self._compare(all(low == high for low, high in actual["channel_extrema"]),
                                     "exact_region_uniformity", actual)
            return "indeterminate", "region_rgb_distribution", actual, "Exact uniformity requires a plain RGB PNG and a bounded claim."
        if claim.kind == "region_color_coverage":
            actual = self._region_stats(region)
            if image.format == "PNG" and actual["color_counts"] and expected["percent"] <= 100:
                color = _rgb(expected["color"])
                count = sum(n for n, rgb in actual["color_counts"] if rgb == color)
                return self._compare(count * 100 == expected["percent"] * actual["pixel_count"],
                                     "exact_region_rgb_coverage", {**actual, "matching_pixels": count},
                                     "Exact named RGB value and pixel area.")
            return "indeterminate", "region_rgb_distribution", actual, "Exact coverage requires an in-range percentage and a bounded PNG palette."
        if claim.kind == "region_color":
            actual = self._region_stats(region)
            if not self.flat or not expected["uniform"] or expected["color"] not in {"black", "white"}:
                return "indeterminate", "region_rgb_distribution", actual, "Exact named region colour is limited to black or white on flat RGB PNGs."
            valid = actual["channel_extrema"] == tuple((c, c) for c in _rgb(expected["color"]))
            return self._compare(valid, "exact_region_rgb", actual)
        if claim.kind == "visible_component":
            if not self.flat:
                return "indeterminate", "flat_png_components", {}, "Component checks require a low-palette opaque RGB PNG with a uniform border."
            actual = self._region_stats(region, components=True)
            zero_foreground = actual["channel_extrema"] == tuple((c, c) for c in self.background)
            count = expected["count"]
            if zero_foreground:
                left, top, right, bottom = region["pixel_box_half_open"]
                # Natural-language location labels have imprecise boundaries.
                # A surrounding margin prevents a near-edge object being treated as absent.
                dx, dy = max(1, (right - left) // 10), max(1, (bottom - top) // 10)
                guard = (max(0, left - dx), max(0, top - dy),
                         min(image.width, right + dx), min(image.height, bottom + dy))
                foreground_nearby = False
                if guard != (left, top, right, bottom):
                    with image.crop(guard) as expanded:
                        foreground_nearby = expanded.getextrema() != actual["channel_extrema"]
                actual = {**actual, "background_rgb": self.background, "guard_box_half_open": guard}
                if foreground_nearby:
                    return "indeterminate", "exact_background_region", actual, "Foreground touches the region's location margin."
                return self._compare(count == 0, "exact_background_region", actual,
                                     "Only exact background pixels in the region and guard margin.")
            if not actual["components"]:
                return "indeterminate", "flat_png_components", actual, "Region component budget exceeded."
            templates = [item for item in actual["components"] if item["shapes"] and
                         (expected["shape"] in {"shape", "object"} or expected["shape"] in item["shapes"])]
            matches = [item for item in templates if not expected["color"] or item["rgb"] == _rgb(expected["color"])]
            actual = {**actual, "matching_templates": len(matches), "background_rgb": self.background}
            if count is None and matches or count == 0 and matches:
                return self._compare(count is None, "exact_png_component_template", actual,
                                     "Exact isolated raster templates; component boxes are crop-local.")
            if count and matches:
                if count < len(matches) or (
                    len(templates) == len(matches) and all(item["shapes"] for item in actual["components"])
                ):
                    return self._compare(count == len(matches), "exact_png_component_template", actual,
                                         "Counts isolated exact templates; component boxes are crop-local.")
            return "indeterminate", "flat_png_components", actual, "No reliable match does not establish absence or an object count."
        return "indeterminate", "none", {}, claim.reason or "The property is outside the local measurement contract."

    @staticmethod
    def _compare(matches: bool, method: str, actual: dict, note: str = "") -> tuple[str, str, dict, str]:
        return ("supported" if matches else "contradicted", method, actual, note)

    def measure(self, claim: Claim, claim_id: str, criteria: list[str]) -> dict:
        start = time.perf_counter()
        region = region_box(claim.region, self.image.width, self.image.height) if claim.region and self.image else None
        self.count += 1
        verdict, method, actual, limitation = (
            self._measure(claim, region) if self.count <= MAX_CLAIMS else
            ("indeterminate", "none", {}, "Claim budget exceeded.")
        )
        if claim.kind == "pixel_color":
            region = {"coordinate_system": "encoded_raster_top_left",
                      "pixel": [claim.expected["x"], claim.expected["y"]]}
        return {"claim_id": claim_id, "asset_id": self.asset_id, "image_sha256": self.sha256,
                "type": claim.kind, "region": region, "expected": claim.expected, "actual": actual,
                "method": method, "result": verdict, "limitations": [limitation] if limitation else [],
                "criterion_keys": criteria, "latency_ms": round((time.perf_counter() - start) * 1000, 3)}


def _matches_value(value: Any, expected: frozenset | type | None) -> bool:
    if isinstance(expected, frozenset):
        return isinstance(value, str) and value in expected
    return type(value) is expected if expected is not None else value is None


_MEASURABLE = {
    "dimensions": {"width": int, "height": int},
    "aspect_ratio": {"width": int, "height": int},
    "pixel_color": {"x": int, "y": int, "rgb": list},
    "border_uniformity": {"uniform": bool},
    "border_color": {"color": COLORS},
    "region_uniformity": {"exact": bool},
    "region_color": {"color": COLORS, "uniform": bool},
    "region_color_coverage": {"color": COLORS, "percent": int},
    "visible_component": {"shape": SHAPES, "color": COLORS, "count": int},
    "relative_size": {"relation": frozenset({"larger", "smaller"}), "relative_to": str},
}
_NON_MEASURABLE = {
    "design_impression": ("subjective", {"impression": frozenset(IMPRESSIONS)}),
    "visual_identity": ("semantic", {"description": str}),
    "reference_expectation": ("reference", {"description": str}),
    "uncertain_observation": ("uncertain", {"description": str}),
}
_WHOLE_RASTER = {"dimensions", "aspect_ratio", "pixel_color", "border_uniformity", "border_color"}


def _decode_claim(raw: Any, evidence_region: str, raster: RasterGrounding) -> tuple[str | None, Claim]:
    invalid = Claim("malformed", reason="Invalid structured claim fields, category, region or image identity.")
    try:
        row = StructuredClaim.model_validate(raw)
    except ValidationError:
        return None, invalid
    kind, value = row.property, row.value
    if kind in _MEASURABLE:
        category, fields = "measurable", _MEASURABLE[kind]
    elif kind in _NON_MEASURABLE:
        category, fields = _NON_MEASURABLE[kind]
    else:
        return row.id, invalid
    value = dict(value)
    if isinstance(value.get("color"), str):
        value["color"] = _normalize(value["color"])
    if isinstance(value.get("shape"), str):
        value["shape"] = _normalize(value["shape"])
    if kind == "visible_component":
        value.setdefault("color", None)
        value.setdefault("count", None)
    if (row.category != category or
        (row.region is not None and REGION_ALIASES.get(_normalize(row.region.replace("_", " "))) != evidence_region)
        or (kind in _WHOLE_RASTER and evidence_region != "whole_image")
        or (row.image_sha256 is not None and row.image_sha256 != raster.sha256)
        or value.keys() != fields.keys()
        or any(
            not _matches_value(value[key], field) and
            not (kind == "visible_component" and key in {"color", "count"} and value[key] is None)
            for key, field in fields.items()
        )
    ):
        return row.id, invalid
    if any(type(item) is int and not 0 <= item <= 1_000_000 for item in value.values()):
        return row.id, invalid
    if kind == "pixel_color" and (len(value["rgb"]) != 3 or any(type(c) is not int for c in value["rgb"])):
        return row.id, invalid
    if (kind in {"border_uniformity", "region_uniformity", "region_color"}
        and not value.get("uniform", value.get("exact"))):
        return row.id, invalid
    if kind == "relative_size":
        if not _ID.fullmatch(value["relative_to"]) or value["relative_to"] == row.id:
            return row.id, invalid
        return row.id, Claim(kind, evidence_region, value, "No verified relative size measurement is available.")
    if "description" in value and not 0 < len(value["description"].strip()) <= 240:
        return row.id, invalid
    return row.id, Claim(kind, evidence_region if kind != "design_impression" else None, value)


def _category(claim: Claim) -> str:
    if claim.kind in _MEASURABLE or claim.kind in {"object_ordinal", "background_lightness"}:
        return "measurable"
    return _NON_MEASURABLE.get(claim.kind, ("unresolved", {}))[0]


def _format_claim(claim: Claim) -> str:
    value = claim.expected
    region = (claim.region or "whole_image").replace("_", " ")
    if claim.kind == "visible_component":
        count, color, shape = value["count"], value["color"], value["shape"]
        label = f"{color} {shape}" if color else shape
        location = "in the image" if region == "whole image" else f"in the {region}"
        if count is None:
            article = "An" if label[0] in "aeiou" else "A"
            return f"{article} {label} is visible {location}."
        if count == 0:
            return f"No {label} is visible {location}."
        return f"{count} {label}{' is' if count == 1 else 's are'} visible {location}."
    if claim.kind == "dimensions":
        return f"The image is {value['width']} × {value['height']} pixels."
    if claim.kind == "aspect_ratio":
        return f"The image aspect ratio is {value['width']}:{value['height']}."
    if claim.kind == "pixel_color":
        return f"Pixel at ({value['x']}, {value['y']}) is RGB({', '.join(map(str, value['rgb']))})."
    if claim.kind == "border_color":
        return f"The background is {value['color']}."
    if claim.kind == "border_uniformity":
        return "The image border is uniform."
    if claim.kind == "region_color":
        return f"The {region} region is uniformly {value['color']}."
    if claim.kind == "region_uniformity":
        return f"The {region} region is exactly uniform."
    if claim.kind == "region_color_coverage":
        return f"{value['color'].capitalize()} covers exactly {value['percent']}% of the {region} region."
    if claim.kind == "design_impression":
        return f"Design impression: {IMPRESSIONS[value['impression']]}"
    raise ValueError("Cannot render an unresolved visual claim.")


def _entails(evidence: Claim, assertion: Claim) -> bool:
    if evidence.kind != assertion.kind:
        return False
    if evidence.kind not in _WHOLE_RASTER and evidence.region != assertion.region:
        if not (evidence.kind == "visible_component" and assertion.region == "whole_image"
                and assertion.expected["count"] is None and evidence.expected["count"] != 0):
            return False
    if evidence.kind == "visible_component":
        return (
            evidence.expected["shape"] == assertion.expected["shape"]
            and (assertion.expected["color"] is None or evidence.expected["color"] == assertion.expected["color"])
            and (evidence.expected["count"] == assertion.expected["count"]
                 or (assertion.expected["count"] is None and evidence.expected["count"] != 0))
        )
    if evidence.kind == "aspect_ratio":
        actual, expected = evidence.expected, assertion.expected
        return (bool(expected["width"] and expected["height"]) and
                actual["width"] * expected["height"] == actual["height"] * expected["width"])
    return evidence.expected == assertion.expected


def _refutes(evidence: Claim, requirement: Claim) -> bool:
    if evidence.kind != requirement.kind or _entails(evidence, requirement):
        return False
    if evidence.kind in {"dimensions", "aspect_ratio"}:
        return bool(requirement.expected["width"] and requirement.expected["height"])
    if evidence.kind == "pixel_color":
        return all(evidence.expected[key] == requirement.expected[key] for key in ("x", "y"))
    if evidence.kind != "visible_component" or evidence.region != requirement.region:
        return False
    actual, expected = evidence.expected, requirement.expected
    if actual["shape"] != expected["shape"] or actual["color"] != expected["color"]:
        return False
    if actual["count"] == 0 or expected["count"] == 0:
        return True
    return actual["count"] is not None and expected["count"] is not None


def _requirement_claims(text: str) -> list[Claim]:
    statement = re.sub(
        r"^(?:there (?:must|should) be|(?:the )?image must (?:contain|show|have)|(?:include|show|place))\s+",
        "", text, flags=re.I,
    )
    return parse_claims(statement)


@dataclass
class AssessedClaim:
    claim: Claim
    record: dict
    evidence_id: str
    provider_id: str | None = None
    public: dict | None = None


def ground_review(
    provider_draft: ImageEvaluationDraft,
    draft: EvaluationDraft,
    raster: RasterGrounding,
    *,
    criteria: dict[str, str] | None = None,
    responsibilities: dict[str, str] | None = None,
) -> tuple[DeliveredEvaluationDraft, list[dict], dict]:
    """Build all deliverable visual prose from validated claims and bounded advisory language."""
    started = time.perf_counter()
    claims, observations, effects, visible = [], {}, [], []
    finding_dependencies = {}
    evidence: dict[str, list[AssessedClaim]] = {}
    claim_index: dict[str, AssessedClaim] = {}
    duplicate_ids = set()
    requirements = {key: _requirement_claims(value) for key, value in (criteria or {}).items()}

    def measure(claim, source_id, keys, *, evidence_id=None, provider_id=None):
        row = raster.measure(claim, source_id, keys)
        row["category"] = _category(claim)
        if evidence_id is not None:
            row.update(evidence_id=evidence_id, provider_claim_id=provider_id)
        claims.append(row)
        return row

    for item in provider_draft.visible_details:
        related = [finding for finding in provider_draft.criteria if item.id in finding.evidence_ids]
        legacy = item.claims is None and "claims" not in item.model_fields_set
        structured = isinstance(item.claims, list) and 0 < len(item.claims) <= 8
        if legacy:
            parsed = [(None, claim) for claim in parse_claims(item.detail, item.region)]
        elif structured:
            parsed = [_decode_claim(raw, item.region, raster) for raw in item.claims]
        else:
            parsed = [(None, Claim("malformed", reason="Expected one to eight structured claims."))]
        if not _ID.fullmatch(item.id):
            parsed = [(None, Claim("malformed", reason="Invalid evidence identifier."))]
        if structured:
            # Text is private. Recognizable omitted properties still affect any
            # finding citing this evidence without selecting atomic claim IDs.
            for claim in parse_claims(item.detail, item.region):
                if claim.kind != "unresolved" and not any(_entails(known, claim) for _, known in parsed):
                    parsed.append((None, Claim("unlinked_property", claim.region, reason="The prose adds an undeclared property.")))
        entries = evidence[item.id] = []
        for index, (provider_id, claim) in enumerate(parsed, 1):
            keys = [
                finding.criterion_key for finding in related
                if "claim_ids" not in finding.model_fields_set or
                isinstance(finding.claim_ids, list) and provider_id is not None and provider_id in finding.claim_ids
            ]
            row = measure(claim, f"visual:{item.id}:{index}", keys, evidence_id=item.id, provider_id=provider_id)
            checked = AssessedClaim(claim, row, item.id, provider_id)
            entries.append(checked)
            if provider_id is not None:
                if provider_id in claim_index:
                    duplicate_ids.add(provider_id)
                claim_index[provider_id] = checked

    for observation_index, item in enumerate(provider_draft.visible_details, 1):
        entries = evidence[item.id]
        for index, entry in enumerate(entries, 1):
            row, claim = entry.record, entry.claim
            if entry.provider_id in duplicate_ids:
                row.update(result="indeterminate", limitations=["The claim identifier is not unique."])
            if claim.kind == "relative_size" and claim.expected and (
                (target := claim_index.get(claim.expected["relative_to"])) is None
                or target.provider_id in duplicate_ids or target.claim.kind != "visible_component"
            ):
                row["limitations"] = ["Relative size requires a unique comparison object in this review."]
            supported = row["result"] == "supported"
            qualitative = (
                claim.kind == "design_impression" and raster.decodable
                and entry.provider_id not in duplicate_ids
                and row["limitations"] != ["Claim budget exceeded."]
            )
            if not (supported or qualitative):
                continue
            if (claim.kind == "border_uniformity" and entry.provider_id is None and any(
                other.claim.kind in {"border_color", "background_lightness"} for other in entries
            )):
                # A sampled border is a proxy for legacy background statements.
                # Publish the supported background property where applicable.
                continue
            public_id = item.id if len(entries) == 1 else f"v{observation_index}:{index}"
            entry.public = {"id": public_id, "region": claim.region or item.region, "detail": _format_claim(claim),
                            "validation_status": "qualitative" if qualitative else "supported"}
            visible.append(entry.public)
        outcomes = {entry.record["result"] for entry in entries}
        observations[item.id] = ("contradicted" if "contradicted" in outcomes else
                                 "supported" if outcomes == {"supported"} else "indeterminate")

    def linked(evidence_ids, claim_ids, explicitly_linked):
        if not explicitly_linked:
            return [entry for evidence_id in evidence_ids for entry in evidence[evidence_id]]
        if (not isinstance(claim_ids, list) or not claim_ids or len(claim_ids) > MAX_CLAIMS
            or any(not isinstance(name, str) or name not in claim_index or name in duplicate_ids for name in claim_ids)
            or len(set(claim_ids)) != len(claim_ids)):
            return []
        rows = [claim_index[name] for name in claim_ids]
        return rows if {row.evidence_id for row in rows} == set(evidence_ids) else []

    def check_finding(finding_id, evidence_ids, texts, *, claim_ids=None, explicitly_linked=False, key=None,
                      wanted=(), assessment=None, advice=False):
        rows = linked(evidence_ids, claim_ids, explicitly_linked)
        eligible = [entry for entry in rows if entry.public or (
            entry.claim.kind == "border_uniformity" and entry.record["result"] == "supported"
        )]
        factual = [entry.claim for entry in eligible if entry.record["result"] == "supported"]
        anchors = [entry.claim for entry in eligible]
        impressions = {claim.expected["impression"] for claim in anchors if claim.kind == "design_impression"}
        outputs, directly_contradicted = [], False
        for text_index, text in enumerate(texts, 1):
            normalized = _normalize(text)
            if advice and impressions.intersection(_ADVICE.get(normalized, ())):
                outputs.append(text)
                continue
            if advice and normalized.startswith("add "):
                desired = _requirement_claims(normalized.removeprefix("add "))
                if (all(any(_refutes(anchor, assertion) for anchor in factual) for assertion in desired)
                    and any(all(any(_entails(assertion, expected) for assertion in desired) for expected in group)
                            for group in requirements.values())):
                    outputs.append(text)
                    continue
            clauses = parse_claims(text)
            for index, clause in enumerate(clauses, 1):
                if clause.kind != "design_impression":
                    record = measure(clause, f"{finding_id}:statement:{text_index}:{index}", [key] if key else [])
                    directly_contradicted |= record["result"] == "contradicted"
            if all(any(_entails(anchor, clause) for anchor in anchors) for clause in clauses):
                outputs.append(" ".join(_format_claim(clause) for clause in clauses))

        rubric_supported = True
        if assessment in {"met", "partial", "needs_work", "satisfied", "not_satisfied", "partially_satisfied"}:
            comparisons = {
                "supports" if any(_entails(claim, expected) for claim in factual) else
                "refutes" if any(_refutes(claim, expected) for claim in factual) else "unresolved"
                for expected in wanted
            }
            required_state = {
                "met": {"supports"}, "satisfied": {"supports"},
                "needs_work": {"refutes"}, "not_satisfied": {"refutes"},
                "partial": {"supports", "refutes"}, "partially_satisfied": {"supports", "refutes"},
            }
            rubric_supported = comparisons == required_state[assessment]
        if (rows and len(eligible) == len(rows) and len(outputs) == len(texts)
            and not directly_contradicted and rubric_supported):
            finding_dependencies[finding_id] = [row.record["claim_id"] for row in rows]
            return outputs, [entry.public for entry in eligible if entry.public]
        effects.append({
            "finding_id": finding_id, "evidence_ids": evidence_ids,
            "claim_ids": [row.record["claim_id"] for row in rows],
            "contradicted_evidence_ids": sorted({row.evidence_id for row in rows if row.record["result"] == "contradicted"}),
            "contradiction_in_finding": directly_contradicted,
            "reason": "unresolved_visual_dependency" if not rows or len(eligible) != len(rows) else
                      "unverified_rubric_relationship" if not rubric_supported else "unverified_finding_prose",
        })
        return None

    updates = {}
    for field in ("strengths", "mistakes", "improvements"):
        updates[field] = []
        for index, item in enumerate(getattr(provider_draft, field), start=1):
            checked = check_finding(
                f"{field}:{index}", item.evidence_ids, [item.text], claim_ids=item.claim_ids,
                explicitly_linked="claim_ids" in item.model_fields_set, advice=field == "improvements",
            )
            if checked:
                outputs, references = checked
                updates[field].append(f"{outputs[0]} (Visible details: {', '.join(row['id'] for row in references)})")

    updates["criteria"] = []
    adjudication = []
    for item, finding in zip(provider_draft.criteria, draft.criteria, strict=True):
        key = item.criterion_key
        if (item.assessment == "not_assessable" and not item.evidence_ids and
            "claim_ids" not in item.model_fields_set and _normalize(item.feedback) in _ABSTENTIONS):
            adjudication.append(f"criterion:{key}")
            updates["criteria"].append(finding)
            continue
        checked = check_finding(
            f"criterion:{key}", item.evidence_ids, [item.feedback], claim_ids=item.claim_ids,
            explicitly_linked="claim_ids" in item.model_fields_set, key=key,
            wanted=requirements.get(key, ()), assessment=item.assessment,
        )
        if checked:
            outputs, references = checked
            updates["criteria"].append(finding.model_copy(update={"feedback": outputs[0],
                                         "evidence": [row["detail"] for row in references]}))
        else:
            adjudication.append(f"criterion:{key}")
            updates["criteria"].append(finding.model_copy(update={
                "assessment": "not_assessable", "feedback": WITHHELD_FINDING, "evidence": [],
            }))

    updates["responsibility_assessments"] = []
    for item in draft.responsibility_assessments:
        identifier = f"responsibility:{item.responsibility_id}"
        checked = check_finding(
            identifier, [row.visual_detail_id for row in item.evidence if row.visual_detail_id],
            [item.reasoning_summary, *item.missing_information, *item.actionable_guidance],
            wanted=_requirement_claims((responsibilities or {}).get(item.responsibility_id, "")),
            assessment=item.state,
        )
        if checked:
            outputs, _ = checked
            updates["responsibility_assessments"].append(item.model_copy(update={
                "reasoning_summary": outputs[0],
                "missing_information": outputs[1:1 + len(item.missing_information)],
                "actionable_guidance": outputs[1 + len(item.missing_information):],
                "evidence": [ResponsibilityEvidence(source_type="visible_detail", visual_detail_id=row["id"])
                             for row in checked[1]][:12],
            }))
        else:
            adjudication.append(identifier)
            updates["responsibility_assessments"].append(item.model_copy(update={
                "state": "insufficient_evidence", "reasoning_summary": WITHHELD_FINDING,
                "evidence": [], "supporting_references": [], "missing_information": [], "actionable_guidance": [],
            }))
    result = DeliveredEvaluationDraft.model_validate({
        **draft.model_copy(update=updates).model_dump(), "visual_grounding_containment": bool(effects),
    })
    return result, visible, {
        "method_version": METHOD_VERSION,
        "asset_id": raster.asset_id,
        "image_sha256": raster.sha256,
        "expected_sha256": raster.expected_sha256,
        "raster": raster.image_metrics,
        "observations": observations,
        "claims": claims,
        "delivered_finding_dependencies": finding_dependencies,
        "withheld_findings": effects,
        "adjudication_required": adjudication,
        "withheld_observations": [
            item.id for item in provider_draft.visible_details
            if any(entry.public is None and entry.record["result"] != "supported"
                   for entry in evidence[item.id] if entry.claim.kind != "design_impression" or not entry.public)
        ],
        "timing_ms": {"decode": round(raster.decode_ms, 3), "preprocessing": round(raster.preprocessing_ms, 3),
                      "ground_review": round((time.perf_counter() - started) * 1000, 3)},
    }


def public_review(stored: dict) -> tuple[dict, list[dict], bool]:
    """Project an image review safely without rewriting previously stored data."""
    result = dict(stored)
    is_image = "visual_evidence" in result or AUDIT_KEY in result
    visible = result.pop("visual_evidence", [])
    audit = result.pop(AUDIT_KEY, None)
    if not is_image:
        return result, visible, False
    if isinstance(audit, dict) and audit.get("method_version") == METHOD_VERSION:
        result["visual_grounding_containment"] = bool(audit.get("withheld_findings"))
        return result, visible, False
    result.update(
        strengths=[], mistakes=[], improvements=[], guidance=[], missing_evidence=[],
        responsibility_missing_evidence=[], visual_grounding_containment=True,
        criteria=[{**row, "assessment": "not_assessable", "feedback": WITHHELD_FINDING, "evidence": []}
                  for row in result.get("criteria", [])],
        responsibility_assessments=[
            {**row, "state": "insufficient_evidence", "reasoning_summary": WITHHELD_FINDING,
             "evidence": [], "supporting_references": [], "missing_information": [], "actionable_guidance": []}
            for row in result.get("responsibility_assessments", [])
        ],
    )
    return result, [], True

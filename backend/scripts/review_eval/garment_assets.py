"""Draw deterministic product illustrations and inspect the saved raster files."""

from __future__ import annotations

from collections import Counter
from io import BytesIO
from pathlib import Path
from hashlib import sha256

from PIL import Image, ImageChops, ImageDraw, ImageFont

SIZE = (480, 480)
WHITE = (255, 255, 255)
COLOURS = {
    "Navy Blue": ((26, 49, 85), (86, 111, 147), (19, 36, 63)),
    "Black": ((33, 34, 38), (94, 95, 100), (23, 24, 27)),
    "Beige": ((213, 189, 149), (133, 104, 73), (186, 157, 116)),
    "Maroon": ((118, 34, 59), (182, 104, 120), (89, 26, 45)),
    "Red": ((186, 47, 38), (244, 145, 130), (141, 31, 26)),
}
DETAIL_BOXES = {
    "ts": (164, 66, 316, 218), "lg": (146, 48, 334, 236),
    "sh": (205, 78, 345, 218), "br": (115, 133, 365, 383),
}


def draw_garment(kind: str, colour: str, *, rear=False, extra_pocket=False) -> Image.Image:
    image = Image.new("RGB", SIZE, WHITE)
    draw = ImageDraw.Draw(image)
    body, seam, trim = COLOURS[colour]

    def panel(points, fill=body, outline=trim):
        draw.polygon(points, fill=fill, outline=outline, width=3)

    def stitch(points):
        draw.line(points, fill=seam, width=3, joint="curve")

    if kind == "ts":
        panel([(175, 83), (210, 75), (270, 75), (305, 83), (376, 130), (347, 205),
               (313, 187), (315, 365), (165, 365), (167, 187), (133, 205), (104, 130)])
        draw.ellipse((203, 58, 277, 107 if rear else 128), fill=WHITE, outline=trim, width=5)
        stitch([(166, 347), (314, 347)])
        stitch([(131, 190), (155, 178)])
        stitch([(349, 190), (325, 178)])
    elif kind == "lg":
        panel([(162, 61), (318, 61), (333, 122), (330, 207), (306, 426),
               (260, 426), (240, 227), (220, 426), (174, 426), (150, 207), (147, 122)])
        panel([(162, 61), (318, 61), (328, 111), (152, 111)], trim)
        stitch([(152, 112), (240, 122 if rear else 112), (328, 112)])
        stitch([(240, 123), (240, 224)])
        stitch([(173, 412), (221, 412)])
        stitch([(259, 412), (307, 412)])
    elif kind == "sh":
        panel([(174, 94), (205, 80), (275, 80), (306, 94), (341, 133), (373, 364),
               (326, 375), (305, 246), (309, 389), (273, 406), (207, 406),
               (171, 389), (175, 246), (154, 375), (107, 364), (139, 133)])
        panel([(205, 80), (275, 80), (294, 105), (263, 132 if rear else 153),
               (240, 115), (217, 132 if rear else 153), (186, 105)], trim)
        stitch([(111, 350), (156, 358)])
        stitch([(369, 350), (324, 358)])
        if rear:
            stitch([(175, 146), (305, 146)])
            stitch([(240, 149), (240, 195)])
        else:
            stitch([(238, 118), (238, 403)])
            for y in (137, 176, 216, 256, 296, 336, 376):
                draw.ellipse((242, y - 3, 248, y + 3), fill=trim)
            panel([(265, 158), (297, 158), (297, 198), (281, 205), (265, 198)], trim, seam)
            if extra_pocket:
                panel([(183, 158), (215, 158), (215, 198), (199, 205), (183, 198)], trim, seam)
    elif kind == "br":
        panel([(116, 147), (364, 147), (354, 219), (321, 237), (294, 268),
               (275, 325), (205, 325), (186, 268), (159, 237), (126, 219)])
        panel([(116, 147), (364, 147), (360, 178), (120, 178)], trim)
        stitch([(121, 178), (359, 178)])
        stitch([(154, 228), (203, 284 if rear else 249), (277, 284 if rear else 249), (326, 228)])
    else:
        raise ValueError(f"Unknown garment kind {kind}")
    return image


def raster(kind: str, colour: str, view: str) -> Image.Image:
    image = draw_garment(kind, colour, rear=view == "rear")
    if view == "detail":
        return image.crop(DETAIL_BOXES[kind]).resize(SIZE, Image.Resampling.NEAREST)
    if view in {"front", "rear"}:
        return image
    if view == "defect":
        if kind == "ts":
            red = draw_garment(kind, "Red")
            red.paste((224, 224, 224), mask=red.point(lambda value: 255 if value == 255 else 0).convert("L"))
            return red
        if kind == "lg":
            shifted = Image.new("RGB", (480, 360), WHITE)
            shifted.paste(image.crop((0, 0, 480, 359)), (73, -7))
            ImageDraw.Draw(shifted).rectangle((19, 19, 52, 52), fill=(0, 0, 255))
            return shifted
        if kind == "sh":
            image = draw_garment(kind, colour, extra_pocket=True)
            draw = ImageDraw.Draw(image)
            draw.text((174, 432), "180 GSM", font=ImageFont.load_default(size=24), fill=(0, 0, 0))
            return image
        return draw_garment("ts", "Navy Blue")
    if view == "ambiguous":
        if kind == "ts":
            return image
        draw = ImageDraw.Draw(image)
        if kind == "lg":
            draw.rectangle((0, 0, 479, 95), fill=(213, 219, 228))
            draw.rectangle((0, 0, 239, 95), fill=(235, 229, 215))
        elif kind == "sh":
            return draw_garment(kind, colour, rear=True).crop((72, 230, 408, 460)).resize(
                SIZE, Image.Resampling.NEAREST,
            )
        else:
            draw.rectangle((110, 124, 370, 196), fill=(184, 181, 181))
        return image
    raise ValueError(f"Unknown view {view}")


def encode(image: Image.Image, *, with_notice=True) -> bytes:
    from PIL.PngImagePlugin import PngInfo

    output = BytesIO()
    info = PngInfo()
    if with_notice:
        info.add_text("Source", "Synthetic validation data | deterministic garment illustration")
    image.save(output, format="PNG", pnginfo=info, compress_level=9)
    return output.getvalue()


def inspect(path: Path) -> dict:
    data = path.read_bytes()
    with Image.open(BytesIO(data)) as image:
        image.load()
        if image.format != "PNG" or image.mode != "RGB" or "Source" not in image.info:
            raise ValueError(f"Unexpected garment raster {path.name}")
        width, height = image.size
        pixels = image.load()
        edges = (set(pixels[x, y] for x in range(width) for y in (0, height - 1))
                 | set(pixels[x, y] for y in range(height) for x in (0, width - 1)))
        histogram = Counter(image.getdata())
        background = pixels[0, 0]
        bounds = ImageChops.difference(image, Image.new("RGB", image.size, background)).getbbox()
    return {
        "width": width, "height": height, "size_bytes": len(data), "sha256": sha256(data).hexdigest(),
        "format": "PNG", "mime_type": "image/png", "outer_edge_uniform": len(edges) == 1,
        "outer_edge_colours_rgb": sorted(map(list, edges)), "palette_size": len(histogram),
        "foreground_bounds_half_open": list(bounds) if bounds else None,
        "pixel_counts": {",".join(map(str, rgb)): count for rgb, count in sorted(histogram.items())},
    }

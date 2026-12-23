"""Deterministic stylized synthetic front/back garment sample generator."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from .contracts import GarmentCategory, parse_category

_CANVAS = 512
_BG = (242, 242, 238)  # #f2f2ee clean studio backdrop


def _new_canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (_CANVAS, _CANVAS), _BG)
    return img, ImageDraw.Draw(img)


def _draw_tshirt(is_back: bool) -> Image.Image:
    img, d = _new_canvas()
    base = (35, 87, 184)      # cobalt blue
    shade = (26, 67, 148)     # side / rib shading
    highlight = (64, 118, 214)
    white = (246, 248, 252)
    sky = (116, 178, 242)

    # Silhouette (fits anchor box nicely: wide short sleeves + torso)
    body_poly = [
        (170, 96),   # left neck shoulder
        (124, 108),  # left shoulder slope
        (36, 188),   # left sleeve top outer
        (78, 268),   # left sleeve bottom outer
        (146, 216),  # left armpit
        (146, 428),  # left hem
        (366, 428),  # right hem
        (366, 216),  # right armpit
        (434, 268),  # right sleeve bottom outer
        (476, 188),  # right sleeve top outer
        (388, 108),  # right shoulder slope
        (342, 96),   # right neck shoulder
    ]
    d.polygon(body_poly, fill=base)

    # Subtle side fold shading
    d.polygon([(146, 216), (170, 216), (170, 428), (146, 428)], fill=shade)
    d.polygon([(342, 216), (366, 216), (366, 428), (342, 428)], fill=shade)
    d.polygon([(180, 128), (218, 128), (206, 404), (178, 404)], fill=highlight)

    # Ribbed hem and sleeve cuffs
    d.rectangle([146, 406, 366, 428], fill=shade)
    d.line([(36, 188), (78, 268)], fill=shade, width=18)
    d.line([(476, 188), (434, 268)], fill=shade, width=18)

    if not is_back:
        # Front deep crewneck cutout filled with studio background + collar rib
        d.pieslice([192, 52, 320, 162], start=0, end=180, fill=shade)
        d.pieslice([204, 52, 308, 144], start=0, end=180, fill=_BG)

        # Crisp white rounded badge + geometric mountain emblem
        d.rounded_rectangle([206, 198, 306, 298], radius=16, fill=white)
        d.polygon([(218, 282), (246, 232), (274, 282)], fill=base)
        d.polygon([(246, 282), (272, 240), (294, 282)], fill=sky)
        d.ellipse([270, 212, 290, 232], fill=sky)
        d.rectangle([206, 316, 306, 330], fill=sky)
    else:
        # Back high crewneck
        d.pieslice([192, 68, 320, 130], start=0, end=180, fill=shade)
        d.pieslice([204, 68, 308, 114], start=0, end=180, fill=_BG)

        # Bold horizontal athletic stripe
        d.rectangle([146, 186, 366, 214], fill=sky)
        d.rectangle([146, 174, 366, 184], fill=white)

        # Crisp geometric "07" back print (legible at 32x32 without font deps)
        # Digit "0"
        d.rounded_rectangle([186, 242, 248, 354], radius=18, fill=white)
        d.rounded_rectangle([206, 264, 228, 332], radius=8, fill=base)
        # Digit "7"
        d.rectangle([264, 242, 328, 264], fill=white)
        d.polygon([(308, 264), (328, 264), (296, 354), (272, 354)], fill=white)

    return img


def _draw_hoodie(is_back: bool) -> Image.Image:
    img, d = _new_canvas()
    base = (36, 94, 69)       # forest green
    shade = (26, 68, 50)
    highlight = (52, 122, 92)
    cream = (238, 232, 214)
    cord = (224, 216, 194)

    # Wide hood rising into upper anchor box (head zone)
    hood_poly = [
        (178, 152),
        (164, 92),
        (192, 42),
        (256, 28),
        (320, 42),
        (348, 92),
        (334, 152),
    ]
    d.polygon(hood_poly, fill=shade if not is_back else base)

    # Body + sleeves
    body_poly = [
        (164, 146),
        (114, 164),
        (28, 250),
        (68, 334),
        (138, 272),
        (138, 466),
        (374, 466),
        (374, 272),
        (444, 334),
        (484, 250),
        (398, 164),
        (348, 146),
    ]
    d.polygon(body_poly, fill=base)

    # Side & underarm shading
    d.polygon([(138, 272), (164, 272), (164, 466), (138, 466)], fill=shade)
    d.polygon([(348, 272), (374, 272), (374, 466), (348, 466)], fill=shade)
    d.polygon([(176, 184), (214, 184), (204, 344), (174, 344)], fill=highlight)

    # Ribbed waistband & sleeve cuffs
    d.rectangle([138, 434, 374, 466], fill=shade)
    d.line([(28, 250), (68, 334)], fill=shade, width=22)
    d.line([(484, 250), (444, 334)], fill=shade, width=22)

    if not is_back:
        # Hood dark opening facing viewer
        d.ellipse([200, 62, 312, 156], fill=(18, 46, 34))
        # Neck overlap V
        d.polygon([(216, 148), (296, 148), (256, 188)], fill=shade)
        # Cream drawstrings
        d.rectangle([232, 164, 242, 258], fill=cord)
        d.rectangle([270, 164, 280, 248], fill=cord)
        d.ellipse([228, 254, 246, 270], fill=cream)
        d.ellipse([266, 244, 284, 260], fill=cream)
        # Kangaroo pocket
        pocket_poly = [
            (178, 326),
            (334, 326),
            (346, 412),
            (166, 412),
        ]
        d.polygon(pocket_poly, fill=shade)
        d.rectangle([186, 326, 326, 336], fill=highlight)
        # Diagonal pocket entries
        d.line([(166, 404), (186, 338)], fill=base, width=8)
        d.line([(346, 404), (326, 338)], fill=base, width=8)
    else:
        # Back hood seam drape
        d.polygon([(180, 150), (332, 150), (308, 198), (204, 198)], fill=shade)
        d.line([(256, 34), (256, 152)], fill=shade, width=8)
        d.line([(194, 52), (256, 144)], fill=highlight, width=6)

        # Cream diamond crest emblem
        outer_diamond = [(256, 232), (322, 314), (256, 396), (190, 314)]
        inner_diamond = [(256, 258), (296, 314), (256, 370), (216, 314)]
        d.polygon(outer_diamond, fill=cream)
        d.polygon(inner_diamond, fill=base)
        d.rectangle([210, 304, 302, 324], fill=cream)
        d.ellipse([244, 276, 268, 300], fill=cream)

    return img


def _draw_pants(is_back: bool) -> Image.Image:
    img, d = _new_canvas()
    base = (46, 60, 90)       # slate indigo
    shade = (32, 42, 66)
    highlight = (68, 86, 124)
    stitch = (206, 154, 88)   # subtle warm amber stitching
    button = (212, 206, 190)

    # Left & right legs + waist block with clean center gap sized for mannequin legs
    waist = [(150, 46), (362, 46), (366, 140), (146, 140)]
    left_leg = [(146, 140), (248, 140), (242, 474), (150, 474)]
    right_leg = [(264, 140), (366, 140), (362, 474), (270, 474)]
    crotch_bridge = [(240, 130), (272, 130), (266, 174), (246, 174)]

    d.polygon(waist, fill=base)
    d.polygon(crotch_bridge, fill=shade)
    d.polygon(left_leg, fill=base)
    d.polygon(right_leg, fill=base)

    # Waistband & belt loops
    d.rectangle([152, 46, 360, 82], fill=shade)
    for lx in (176, 250, 326):
        d.rectangle([lx, 46, lx + 12, 86], fill=highlight)

    # Center leg crease highlight + outer shading
    d.polygon([(186, 140), (206, 140), (202, 456), (182, 456)], fill=highlight)
    d.polygon([(306, 140), (326, 140), (330, 456), (310, 456)], fill=highlight)
    d.rectangle([150, 452, 242, 474], fill=shade)
    d.rectangle([270, 452, 362, 474], fill=shade)

    if not is_back:
        # Fly seam + button
        d.line([(256, 82), (256, 158)], fill=shade, width=8)
        d.line([(256, 158), (246, 172)], fill=shade, width=6)
        d.ellipse([246, 54, 266, 74], fill=button)
        # Angled front pockets with contrast stitch
        d.line([(152, 92), (196, 148)], fill=stitch, width=7)
        d.line([(360, 92), (316, 148)], fill=stitch, width=7)
        d.line([(152, 98), (190, 148)], fill=shade, width=6)
        d.line([(360, 98), (322, 148)], fill=shade, width=6)
    else:
        # Back yoke seam
        d.line([(150, 98), (256, 118)], fill=shade, width=7)
        d.line([(362, 98), (256, 118)], fill=shade, width=7)
        # Two patch back pockets with accent stitching
        lp = [(164, 132), (232, 132), (230, 198), (198, 214), (166, 198)]
        rp = [(280, 132), (348, 132), (346, 198), (314, 214), (282, 198)]
        d.polygon(lp, fill=shade)
        d.polygon(rp, fill=shade)
        d.line([(164, 138), (232, 138)], fill=stitch, width=6)
        d.line([(280, 138), (348, 138)], fill=stitch, width=6)
        d.line([(170, 168), (226, 168)], fill=stitch, width=4)
        d.line([(286, 168), (342, 168)], fill=stitch, width=4)

    return img


def _render_category_pair(category: GarmentCategory) -> tuple[Image.Image, Image.Image]:
    if category == GarmentCategory.TSHIRT:
        return _draw_tshirt(False), _draw_tshirt(True)
    if category == GarmentCategory.HOODIE:
        return _draw_hoodie(False), _draw_hoodie(True)
    return _draw_pants(False), _draw_pants(True)


def _default_sample_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "sample_assets"


def ensure_sample_assets(output_dir: Optional[Path | str] = None) -> dict[str, tuple[Path, Path]]:
    """Writes deterministic sample front/back PNG pairs to disk if missing."""
    target_dir = Path(output_dir) if output_dir is not None else _default_sample_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, tuple[Path, Path]] = {}

    for cat in (GarmentCategory.TSHIRT, GarmentCategory.HOODIE, GarmentCategory.PANTS):
        f_path = target_dir / f"{cat.value}_front.png"
        b_path = target_dir / f"{cat.value}_back.png"
        if not f_path.is_file() or not b_path.is_file():
            front_img, back_img = _render_category_pair(cat)
            front_img.save(f_path, format="PNG")
            back_img.save(b_path, format="PNG")
        result[cat.value] = (f_path, b_path)
    return result


def get_sample_pair_bytes(category: GarmentCategory | str) -> tuple[bytes, bytes]:
    """Returns PNG byte pairs `(front_bytes, back_bytes)` for a sample category."""
    cat = parse_category(category)
    front_img, back_img = _render_category_pair(cat)
    f_buf = BytesIO()
    b_buf = BytesIO()
    front_img.save(f_buf, format="PNG")
    back_img.save(b_buf, format="PNG")
    return f_buf.getvalue(), b_buf.getvalue()

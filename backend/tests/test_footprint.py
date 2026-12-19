from io import BytesIO
from pathlib import Path

from helpers import codes, run, wall_set
from PIL import Image, ImageDraw

from app.plan.postprocess import AreaTarget
from app.plan.review import area_m2
from app.plan.schema import Crop
from app.vision.raw import RawExtraction


def source():
    """Synthetic silhouette from the reported 754×606 upload bounds."""
    image = Image.new("RGB", (754, 606), "white")
    draw = ImageDraw.Draw(image)
    draw.polygon(
        [
            (154, 6),
            (708, 6),
            (708, 18),
            (727, 20),
            (737, 23),  # isolated ink before the sustained railing edge
            (727, 24),
            (732, 30),
            (749, 33),
            (749, 56),
            (753, 60),
            (752, 110),
            (749, 120),
            (749, 200),
            (753, 210),
            (751, 230),
            (749, 240),
            (749, 366),
            (742, 370),
            (742, 380),
            (749, 390),
            (749, 400),
            (716, 410),
            (716, 520),
            (753, 530),
            (749, 540),
            (753, 550),
            (738, 570),
            (720, 580),
            (716, 600),
            (717, 605),
            (6, 605),
            (6, 547),
            (27, 547),
            (27, 154),
            (154, 154),
        ],
        fill="#eeeeee",
    )
    draw.rectangle((638, 0, 708, 18), fill="black")
    draw.polygon([(638, 18), (708, 18), (727, 20), (732, 30), (638, 30)], fill="black")
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def test_balconies():
    raw = RawExtraction.model_validate_json(Path("fixtures/balcony_raw.json").read_bytes())
    plan = run(raw, image_width=754, image_height=606, png=source()).plan
    assert {"工作陽台": "utility", "陽台": "balcony", "主臥室": "master_bedroom"}.items() <= {
        r.name: r.type for r in plan.rooms
    }.items()
    assert not {"ORPHAN_LABEL", "DANGLING_WALL"} & set(codes(plan))

    edges = wall_set(plan.walls)
    (x, top), (_, bottom) = next((a, b) for a, b in edges if a[0] == b[0] and a[0] > 12800)
    assert 330 <= top <= 370
    assert bottom == 3710
    assert ((11070, top), (x, top)) in edges
    assert ((11710, bottom), (x, bottom)) in edges

    target = AreaTarget(35)
    scaled = run(raw, image_width=754, image_height=606, png=source(), area=target).plan
    assert "AREA_SCALE_APPLIED" in codes(scaled)
    assert len(scaled.rooms) == 8
    assert abs(sum(map(area_m2, scaled.rooms)) - target.m2) < 1


def test_no_outline(sample_raw_dict):
    assert run(sample_raw_dict, png=Path("fixtures/sample_2r2l.png").read_bytes()) == run(sample_raw_dict)
    raw = RawExtraction.model_validate_json(Path("fixtures/balcony_raw.json").read_bytes())
    args = dict(image_width=754, image_height=606)
    baseline = run(raw, **args).plan
    image = Image.new("RGB", (754, 606), "white")
    ImageDraw.Draw(image).line([(300, 12), (750, 12), (750, 580)], fill="black")
    buf = BytesIO()
    image.save(buf, "PNG")
    assert run(raw, png=buf.getvalue(), **args).plan == baseline
    for warning in baseline.extraction.warnings:
        if warning.code == "DANGLING_WALL":
            assert set(warning.refs) <= {w.id for w in baseline.walls}


def test_crop_excludes_adjacent_drawing():
    raw = RawExtraction.model_validate_json(Path("fixtures/balcony_raw.json").read_bytes())
    sheet = Image.new("RGB", (1100, 606), "white")
    sheet.paste(Image.open(BytesIO(source())), (0, 0))
    ImageDraw.Draw(sheet).rectangle((800, 20, 1050, 590), fill="gray")
    buf = BytesIO()
    sheet.save(buf, "PNG")
    cropped = run(
        raw,
        image_width=1100,
        image_height=606,
        png=buf.getvalue(),
        crop=Crop(x=4, y=2, width=750, height=604),
    ).plan
    single = run(raw, image_width=754, image_height=606, png=source()).plan
    assert cropped.walls == single.walls
    assert cropped.rooms == single.rooms

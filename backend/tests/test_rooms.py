"""Bounded-face room derivation, including the review's failure cases (#5)."""

from __future__ import annotations

import itertools
import random

from app.plan.geometry import canonical_polygon, signed_area
from app.plan.rectify import WorkWall, rectify
from app.plan.rooms import GraphWall, find_faces


def faces_of(walls: list[tuple[tuple[float, float], tuple[float, float], float]]):
    """rectify (split/snap) then trace faces; returns canonical clear polygons."""
    work = [WorkWall(a=a, b=b, t=t, kind="interior") for a, b, t in walls]
    rect = rectify(work, [])
    res = find_faces([GraphWall(w.id, w.a, w.b, w.thickness) for w in rect.walls])
    return sorted(canonical_polygon(f.clear) for f in res.faces), res


RECT_6x4 = [
    ((0, 0), (6000, 0), 200),
    ((6000, 0), (6000, 4000), 200),
    ((0, 4000), (6000, 4000), 200),
    ((0, 0), (0, 4000), 200),
]
DIVIDER = ((3000, 0), (3000, 4000), 100)
LEFT = ((100, 100), (2950, 100), (2950, 3900), (100, 3900))
RIGHT = ((3050, 100), (5900, 100), (5900, 3900), (3050, 3900))


def test_divider_touching_unsplit_walls_gives_two_rooms() -> None:
    polys, _ = faces_of([*RECT_6x4, DIVIDER])
    assert polys == sorted([LEFT, RIGHT])


def test_split_t_joints_and_rotated_edge_list_identical() -> None:
    split = [
        ((0, 0), (3000, 0), 200),
        ((3000, 0), (6000, 0), 200),
        ((6000, 0), (6000, 4000), 200),
        ((3000, 4000), (6000, 4000), 200),
        ((0, 4000), (3000, 4000), 200),
        ((0, 0), (0, 4000), 200),
        DIVIDER,
    ]
    first, _ = faces_of(split)
    for k in range(len(split)):
        rotated = split[k:] + split[:k]
        polys, _ = faces_of(rotated)
        assert polys == first == sorted([LEFT, RIGHT]), f"rotation {k}"


def test_rectangle_subdivided_into_17_edges_is_one_room() -> None:
    pts = []
    # perimeter of 6000×4000 split into 17 collinear pieces
    xs = [0, 1000, 2000, 3000, 4000, 5000, 6000]
    ys = [0, 1000, 2000, 3000, 4000]
    for x0, x1 in itertools.pairwise(xs):
        pts.append(((x0, 0), (x1, 0), 200))
        pts.append(((x0, 4000), (x1, 4000), 200))
    for y0, y1 in itertools.pairwise(ys):
        pts.append(((6000, y0), (6000, y1), 200))
    pts.append(((0, 0), (0, 4000), 200))
    assert len(pts) == 17
    polys, _ = faces_of(pts)
    assert polys == [((100, 100), (5900, 100), (5900, 3900), (100, 3900))]


def test_wall_order_and_direction_do_not_matter() -> None:
    walls = [*RECT_6x4, DIVIDER, ((3000, 2000), (6000, 2000), 100)]
    ref, _ = faces_of(walls)
    rng = random.Random(3)
    for _ in range(20):
        w = walls[:]
        rng.shuffle(w)
        w = [(b, a, t) if rng.random() < 0.5 else (a, b, t) for a, b, t in w]
        polys, _ = faces_of(w)
        assert polys == ref
    assert len(ref) == 3


def test_dangling_stub_is_pruned_and_reported() -> None:
    polys, res = faces_of([*RECT_6x4, ((3000, 0), (3000, 1500), 100)])
    assert polys == [((100, 100), (5900, 100), (5900, 3900), (100, 3900))]
    assert len(res.dangling_wall_ids) == 1


def test_open_shape_has_no_room() -> None:
    polys, res = faces_of(RECT_6x4[:3])
    assert polys == []
    assert len(res.dangling_wall_ids) == 3


def test_l_shaped_room_and_edge_sides() -> None:
    walls = [
        GraphWall("t", (0, 0), (4000, 0), 200),
        GraphWall("r1", (4000, 0), (4000, 2000), 200),
        GraphWall("m", (2000, 2000), (4000, 2000), 200),
        GraphWall("r2", (2000, 2000), (2000, 4000), 200),
        GraphWall("b", (0, 4000), (2000, 4000), 200),
        GraphWall("l", (0, 0), (0, 4000), 200),
    ]
    res = find_faces(walls)
    assert len(res.faces) == 1
    f = res.faces[0]
    assert canonical_polygon(f.clear) == (
        (100, 100),
        (3900, 100),
        (3900, 1900),
        (1900, 1900),
        (1900, 3900),
        (100, 3900),
    )
    assert signed_area(f.clear) > 0  # clockwise on screen
    sides = {e.wall_id: e.side for e in f.clear_edges if e}
    # walking a→b along the top wall (→ +x), the room (y > 0) is on the right
    assert sides["t"] == "right"
    # left wall a→b goes down (+y); the room (x > 0) is on the walker's left
    assert sides["l"] == "left"
    assert sides["b"] == "left"
    assert sides["r1"] == "right"


def test_unequal_thickness_insets_each_edge_by_its_own_half() -> None:
    walls = [
        GraphWall("t", (0, 0), (3000, 0), 300),
        GraphWall("r", (3000, 0), (3000, 3000), 100),
        GraphWall("b", (0, 3000), (3000, 3000), 200),
        GraphWall("l", (0, 0), (0, 3000), 120),
    ]
    (f,) = find_faces(walls).faces
    assert canonical_polygon(f.clear) == ((60, 150), (2950, 150), (2950, 2900), (60, 2900))


def test_collinear_runs_with_different_thickness_make_a_jog() -> None:
    walls = [
        GraphWall("t1", (0, 0), (2000, 0), 200),
        GraphWall("t2", (2000, 0), (4000, 0), 100),
        GraphWall("r", (4000, 0), (4000, 3000), 200),
        GraphWall("b", (0, 3000), (4000, 3000), 200),
        GraphWall("l", (0, 0), (0, 3000), 200),
    ]
    (f,) = find_faces(walls).faces
    assert not f.collapsed
    assert (2000, 100) in f.clear and (2000, 50) in f.clear
    assert None in f.clear_edges  # the jog has no wall
    assert len(f.clear) == len(f.clear_edges)


def test_two_components_side_by_side() -> None:
    a = [
        ((0, 0), (2000, 0), 100),
        ((2000, 0), (2000, 2000), 100),
        ((0, 2000), (2000, 2000), 100),
        ((0, 0), (0, 2000), 100),
    ]
    b = [((x0 + 5000, y0), (x1 + 5000, y1), t) for (x0, y0), (x1, y1), t in a]
    polys, _ = faces_of(a + b)
    assert len(polys) == 2


def test_too_narrow_face_collapses() -> None:
    walls = [
        GraphWall("t", (0, 0), (2000, 0), 200),
        GraphWall("r", (2000, 0), (2000, 150), 200),
        GraphWall("b", (0, 150), (2000, 150), 200),
        GraphWall("l", (0, 0), (0, 150), 200),
    ]
    (f,) = find_faces(walls).faces
    assert f.collapsed

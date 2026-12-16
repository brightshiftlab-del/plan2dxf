#!/usr/bin/env python3
"""plan2dxf: turn a small text description of rectangular rooms into a DXF R12 floor plan.

Usage: python plan2dxf.py plan.txt [-o plan.dxf]
No third-party packages required. All dimensions are in millimetres.
"""
import argparse
import math
import shlex
import sys
from pathlib import Path

SIDES = ("north", "south", "east", "west")
LAYERS = {  # name: AutoCAD colour index
    "A-WALL": 7, "A-WALL-PATT": 8, "A-DOOR": 3, "A-GLAZ": 5,
    "A-ANNO-DIMS": 1, "A-ANNO-TEXT": 7, "A-ANNO-TTLB": 7,
}


class PlanError(ValueError):
    pass


def parse(text):
    plan = {"title": "Floor plan", "wall": 200.0, "rooms": {}, "openings": []}
    for number, line in enumerate(text.splitlines(), 1):
        try:
            words = shlex.split(line, comments=True)
            if not words:
                continue
            key, args = words[0].lower(), words[1:]
            if key == "title":
                plan["title"] = " ".join(args)
            elif key == "wall":
                plan["wall"] = float(args[0])
                if not 0 < plan["wall"] < 2000:
                    raise PlanError("wall thickness must be between 0 and 2000")
            elif key == "room":
                name, x, y, w, d = args
                x, y, w, d = float(x), float(y), float(w), float(d)
                if w <= 0 or d <= 0:
                    raise PlanError("room size must be positive")
                if name in plan["rooms"]:
                    raise PlanError(f"room '{name}' is defined twice")
                plan["rooms"][name] = (x, y, x + w, y + d)
            elif key in ("door", "window"):
                room, side, offset, width = args
                if side not in SIDES:
                    raise PlanError(f"side must be one of {', '.join(SIDES)}")
                if float(width) <= 0 or float(offset) < 0:
                    raise PlanError("offset must be >= 0 and width > 0")
                plan["openings"].append((key, room, side, float(offset), float(width)))
            else:
                raise PlanError(f"unknown keyword '{key}'")
        except PlanError as error:
            raise PlanError(f"line {number}: {error}") from None
        except (ValueError, IndexError):
            raise PlanError(f"line {number}: cannot read '{line.strip()}'") from None
    validate(plan)
    return plan


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def validate(plan):
    rooms = list(plan["rooms"].items())
    if not rooms:
        raise PlanError("the plan has no rooms")
    for i, (name, rect) in enumerate(rooms):
        for other, rect2 in rooms[i + 1:]:
            if overlaps(rect, rect2):
                raise PlanError(f"rooms '{name}' and '{other}' overlap")
    for kind, room, side, offset, width in plan["openings"]:
        if room not in plan["rooms"]:
            raise PlanError(f"{kind}: unknown room '{room}'")
        x0, y0, x1, y1 = plan["rooms"][room]
        length = x1 - x0 if side in ("north", "south") else y1 - y0
        if offset + width > length:
            raise PlanError(f"{kind} on {room} {side}: does not fit in a {length:g} mm wall")


def opening_rect(plan, opening):
    """Rectangle cut out of the wall by a door or window."""
    _, room, side, offset, width = opening
    x0, y0, x1, y1 = plan["rooms"][room]
    t = plan["wall"]
    horizontal = side in ("north", "south")
    start = (x0 if horizontal else y0) + offset
    end = start + width
    depth = t
    for other, (a0, b0, a1, b1) in plan["rooms"].items():
        lo, hi = (a0, a1) if horizontal else (b0, b1)
        if other == room or hi <= start or lo >= end:
            continue
        gap = {"north": b0 - y1, "south": y0 - b1, "east": a0 - x1, "west": x0 - a1}[side]
        if 0 <= gap <= 2 * t:
            if lo > start or hi < end:
                raise PlanError(f"opening on {room} {side} crosses a corner of '{other}'")
            depth = gap
    return {
        "north": (start, y1, end, y1 + depth), "south": (start, y0 - depth, end, y0),
        "east": (x1, start, x1 + depth, end), "west": (x0 - depth, start, x0, end),
    }[side]


def wall_cells(plan):
    """Split the drawing into a grid and keep the cells that are solid wall."""
    t = plan["wall"]
    rooms = list(plan["rooms"].values())
    outer = [(a - t, b - t, c + t, d + t) for a, b, c, d in rooms]
    holes = [opening_rect(plan, o) for o in plan["openings"]]
    rects = rooms + outer + holes
    xs = sorted({v for r in rects for v in (r[0], r[2])})
    ys = sorted({v for r in rects for v in (r[1], r[3])})

    def inside(x, y, group):
        return any(r[0] < x < r[2] and r[1] < y < r[3] for r in group)

    cells = set()
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            x, y = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if inside(x, y, outer) and not inside(x, y, rooms) and not inside(x, y, holes):
                cells.add((i, j))
    return xs, ys, cells


def wall_outline(xs, ys, cells):
    """Edges between wall and non-wall, with collinear pieces merged."""
    vertical, horizontal = {}, {}
    for i, j in cells:
        for x, neighbour in ((xs[i], (i - 1, j)), (xs[i + 1], (i + 1, j))):
            if neighbour not in cells:
                vertical.setdefault(x, []).append((ys[j], ys[j + 1]))
        for y, neighbour in ((ys[j], (i, j - 1)), (ys[j + 1], (i, j + 1))):
            if neighbour not in cells:
                horizontal.setdefault(y, []).append((xs[i], xs[i + 1]))
    lines = []
    for table, is_vertical in ((vertical, True), (horizontal, False)):
        for position, spans in table.items():
            spans.sort()
            merged = [list(spans[0])]
            for a, b in spans[1:]:
                if a <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            for a, b in merged:
                lines.append((position, a, position, b) if is_vertical else (a, position, b, position))
    return lines


def build(plan):
    """Return the drawing as a list of entities: LINE, ARC and TEXT tuples."""
    out = []

    def line(layer, x0, y0, x1, y1):
        out.append(("LINE", layer, x0, y0, x1, y1))

    def text(layer, x, y, height, value, angle=0, centre=True):
        out.append(("TEXT", layer, x, y, height, value, angle, centre))

    xs, ys, cells = wall_cells(plan)
    for segment in wall_outline(xs, ys, cells):
        line("A-WALL", *segment)

    step = 150.0
    for i, j in sorted(cells):  # 45 degree hatch, continuous across cells
        x0, x1, y0, y1 = xs[i], xs[i + 1], ys[j], ys[j + 1]
        c = math.floor((y0 - x1) / step) * step
        while c < y1 - x0:
            a, b = max(x0, y0 - c), min(x1, y1 - c)
            if b - a > 1e-6:
                line("A-WALL-PATT", a, a + c, b, b + c)
            c += step

    for opening in plan["openings"]:
        kind, _, side, _, width = opening
        x0, y0, x1, y1 = opening_rect(plan, opening)
        horizontal = side in ("north", "south")
        if kind == "window":
            for f in (0, 0.5, 1):
                if horizontal:
                    line("A-GLAZ", x0, y0 + f * (y1 - y0), x1, y0 + f * (y1 - y0))
                else:
                    line("A-GLAZ", x0 + f * (x1 - x0), y0, x0 + f * (x1 - x0), y1)
            continue
        # Door swings into the named room, hinged at the start of the opening.
        hinge, leaf, start = {
            "north": ((x0, y0), (x0, y0 - width), 270),
            "south": ((x0, y1), (x0, y1 + width), 0),
            "east": ((x0, y0), (x0 - width, y0), 90),
            "west": ((x1, y0), (x1 + width, y0), 0),
        }[side]
        line("A-DOOR", *hinge, *leaf)
        out.append(("ARC", "A-DOOR", hinge[0], hinge[1], width, start, start + 90))

    t = plan["wall"]
    rooms = plan["rooms"]
    min_x = min(r[0] for r in rooms.values()) - t
    min_y = min(r[1] for r in rooms.values()) - t
    max_x = max(r[2] for r in rooms.values()) + t
    max_y = max(r[3] for r in rooms.values()) + t

    for name, (x0, y0, x1, y1) in rooms.items():
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        height = min(180.0, (x1 - x0) / (max(len(name), 11) * 0.9))
        text("A-ANNO-TEXT", cx, cy + height, height, name)
        text("A-ANNO-TEXT", cx, cy - height * 0.6, height * 0.75,
             f"{(x1 - x0) * (y1 - y0) / 1e6:.2f} m2")
        text("A-ANNO-TEXT", cx, cy - height * 2, height * 0.65, f"{x1 - x0:g} x {y1 - y0:g}")

    def dimension(a, b, position, edge, horizontal):
        def point(u, v):
            return (u, v) if horizontal else (v, u)

        for u in (a, b):
            line("A-ANNO-DIMS", *point(u, edge - 100), *point(u, position - 100))
            line("A-ANNO-DIMS", *point(u - 60, position - 60), *point(u + 60, position + 60))
        line("A-ANNO-DIMS", *point(a, position), *point(b, position))
        height = min(120.0, (b - a) * 0.4)  # keep short dimensions readable
        if horizontal:
            text("A-ANNO-DIMS", (a + b) / 2, position + 60, height, f"{b - a:g}")
        else:
            text("A-ANNO-DIMS", position - 60, (a + b) / 2, height, f"{b - a:g}", 90)

    for horizontal, low, high, edge in ((True, min_x, max_x, min_y), (False, min_y, max_y, min_x)):
        k = 0 if horizontal else 1
        points = {low, high}
        for rect in rooms.values():
            if rect[1 - k] - t == edge:  # rooms on the dimensioned facade
                points.update((rect[k], rect[k + 2]))
        points = sorted(points)
        for a, b in zip(points, points[1:]):
            dimension(a, b, edge - 500, edge, horizontal)
        dimension(low, high, edge - 950, edge, horizontal)

    # A3 landscape sheet; pick the first scale that fits.
    for scale in (50, 75, 100, 150, 200, 500):
        sheet_w, sheet_h = 420 * scale, 297 * scale
        need_w, need_h = max_x - min_x + 2400, max_y - min_y + 1400 + 50 * scale
        if need_w <= sheet_w - 20 * scale and need_h <= sheet_h - 20 * scale:
            break
    else:
        raise PlanError("plan is too large for an A3 sheet at 1:500")
    left = (min_x + max_x) / 2 - sheet_w / 2
    bottom = (min_y + max_y) / 2 - sheet_h / 2 - 20 * scale

    def box(x0, y0, x1, y1):
        for segment in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
            line("A-ANNO-TTLB", *segment)

    margin = 10 * scale
    box(left + margin, bottom + margin, left + sheet_w - margin, bottom + sheet_h - margin)
    right, base = left + sheet_w - margin, bottom + margin
    tb_left = right - 170 * scale
    box(tb_left, base, right, base + 35 * scale)
    line("A-ANNO-TTLB", tb_left, base + 18 * scale, right, base + 18 * scale)
    text("A-ANNO-TTLB", tb_left + 4 * scale, base + 24 * scale, 5 * scale, plan["title"], centre=False)
    for k, value in enumerate((f"SCALE 1:{scale} (A3)", "UNITS: mm", "DATE:", "DRAWN BY:")):
        text("A-ANNO-TTLB", tb_left + (4 + 42 * k) * scale, base + 7 * scale, 2.5 * scale, value, centre=False)

    nx, ny, r = right - 20 * scale, bottom + sheet_h - 32 * scale, 8 * scale
    out.append(("ARC", "A-ANNO-TTLB", nx, ny, r, 0, 359.999))
    line("A-ANNO-TTLB", nx, ny - r, nx, ny + r)
    line("A-ANNO-TTLB", nx, ny + r, nx - r * 0.35, ny + r * 0.3)
    line("A-ANNO-TTLB", nx, ny + r, nx + r * 0.35, ny + r * 0.3)
    text("A-ANNO-TTLB", nx, ny + r + 2 * scale, 4 * scale, "N")
    return out


def escape(value):
    return "".join(c if ord(c) < 128 else f"\\U+{ord(c):04X}" for c in value)


def to_dxf(entities):
    d = []

    def g(*pairs):
        for code, value in zip(pairs[::2], pairs[1::2]):
            d.append(f"{code}\n{value}")

    g(0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1009", 0, "ENDSEC")
    g(0, "SECTION", 2, "TABLES")
    g(0, "TABLE", 2, "LTYPE", 70, 1)
    g(0, "LTYPE", 2, "CONTINUOUS", 70, 0, 3, "Solid line", 72, 65, 73, 0, 40, 0.0, 0, "ENDTAB")
    g(0, "TABLE", 2, "LAYER", 70, len(LAYERS))
    for name, colour in LAYERS.items():
        g(0, "LAYER", 2, name, 70, 0, 62, colour, 6, "CONTINUOUS")
    g(0, "ENDTAB", 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES")
    for kind, layer, *p in entities:
        if kind == "LINE":
            g(0, "LINE", 8, layer, 10, p[0], 20, p[1], 11, p[2], 21, p[3])
        elif kind == "ARC":
            g(0, "ARC", 8, layer, 10, p[0], 20, p[1], 40, p[2], 50, p[3], 51, p[4])
        else:
            x, y, height, value, angle, centre = p
            g(0, "TEXT", 8, layer, 10, x, 20, y, 40, height, 1, escape(value), 50, angle)
            if centre:
                g(72, 1, 11, x, 21, y)
    g(0, "ENDSEC", 0, "EOF")
    return "\n".join(d) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make a DXF floor plan from a text file.")
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args(argv)
    output = args.output or args.input.with_suffix(".dxf")
    if output.resolve() == args.input.resolve():
        parser.error("output would overwrite the input file")
    try:
        entities = build(parse(args.input.read_text(encoding="utf-8-sig")))
    except (PlanError, OSError, UnicodeError) as error:
        sys.exit(f"error: {error}")
    output.write_text(to_dxf(entities), encoding="ascii")
    print(f"wrote {output}")


if __name__ == "__main__":
    main()

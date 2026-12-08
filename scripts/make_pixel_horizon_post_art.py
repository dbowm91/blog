"""Draw the Pixel Horizon default post mark.

The default post mark is the picture a post gets when it has no picture of its
own. The classic site's mark is a smooth rounded window; a pixel skin cannot
use it, because a smooth mark on a pixel page reads as a foreign object.

So the skin draws its own: a pixel horizon, built the same way the sprite
sheet is built — by hand, one square at a time, and expressed as the
run-length rectangles that keep the file small.

The mark is an **alpha mask**, not a picture. It carries no colour at all:
every shape is black with an opacity, and the browser uses only the opacity,
so the ink that fills it is the theme's own dim ink. A mark that carries its
own colour belongs to one theme; a mark that borrows the theme's ink belongs
to every one of them. That is what makes it theme-agnostic: the same file
reads as a drawing in the dark and in the light, in a red theme and in a blue
one, without being redrawn.

The mark is also a mark rather than a picture: a sun over a skyline, small and
centred on its band. A post's picture is decoration, and decoration that
covers the whole of the card is louder than the words on it.

The picture is drawn rather than painted on purpose. The sun is cut into
bands the way a pixel artist cuts one, and the bands are cut rather than
faded: a fade is a smooth thing, and the whole point of this skin is that
nothing in it is smooth.

Usage:
    venv/bin/python scripts/make_pixel_horizon_post_art.py

Writes:
    app/static/img/pixel-horizon-post-default.svg
"""

from __future__ import annotations

from pathlib import Path

# The frame the mark sits in, and the smaller picture inside it. The picture
# is centred in the frame, and the frame is what the band is filled with, so
# the mark ends up small and centred rather than spread edge to edge.
FRAME_WIDTH = 160
FRAME_HEIGHT = 90
SCENE_WIDTH = 64
SCENE_HEIGHT = 40
SCENE_X = 48
SCENE_Y = 25

HORIZON = 26

# How much of the ink each part of the picture asks for. The sun is the
# subject and asks for the most; the ground asks for the least. Nothing here
# asks for all of it: the mark sits behind the words on the card, and a mark
# that fights the words is a mark that is too loud.
SUN = 0.62
SUN_BAND = 0.82
RIDGE = 0.40
RIDGE_RIM = 0.58
WINDOW = 0.72
STAR = 0.34
GROUND = 0.18
SIGNAL = 0.70

OUT = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "static"
    / "img"
    / "pixel-horizon-post-default.svg"
)


class Canvas:
    """A grid of opacities. Zero is nothing; one is the whole of the ink."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.pixels: list[list[float]] = [[0.0] * width for _ in range(height)]

    def put(self, x: int, y: int, opacity: float) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.pixels[y][x] = opacity

    def rect(self, x: int, y: int, w: int, h: int, opacity: float) -> None:
        for row in range(y, y + h):
            for col in range(x, x + w):
                self.put(col, row, opacity)

    def blit(self, other: "Canvas", x: int, y: int) -> None:
        """Copy another canvas into this one, whole pixels and no scaling."""
        for row in range(other.height):
            for col in range(other.width):
                opacity = other.pixels[row][col]
                if opacity > 0.0:
                    self.put(x + col, y + row, opacity)


def ridge_tops(towers: tuple[tuple[int, int, int], ...]) -> list[int]:
    """Return the row the ridge starts at, for every column of the scene."""
    tops = [HORIZON] * SCENE_WIDTH
    for left, width, height in towers:
        top = HORIZON - height
        for column in range(left, min(left + width, SCENE_WIDTH)):
            tops[column] = min(tops[column], top)
    return tops


def draw_stars(canvas: Canvas) -> None:
    """Stars, sparse and uneven, thinning out towards the glow."""
    # A fixed pattern rather than a random one: the mark is the same every
    # time it is drawn, and a random mark is one that changes under the
    # reader without being redrawn.
    pattern = ((4, 2), (13, 5), (21, 1), (29, 6), (38, 3), (46, 6), (54, 2), (60, 7), (17, 11))
    for index, (x, y) in enumerate(pattern):
        opacity = SIGNAL if index % 5 == 3 else STAR
        canvas.put(x, y, opacity)
        if index % 3 == 0:
            canvas.put(x + 1, y, opacity)


def draw_sun(canvas: Canvas, tops: list[int]) -> None:
    """The sun: a disc, cut into bands the way the sprite art is cut."""
    centre_x = 32
    centre_y = 19
    radius = 11
    for y in range(centre_y - radius, centre_y + radius + 1):
        span = int((radius**2 - (y - centre_y) ** 2) ** 0.5)
        if span <= 0:
            continue
        # The bands widen towards the bottom of the disc, so the sun reads as
        # a sun and not as a striped ball.
        band = (y - (centre_y - radius)) // 2
        gap = band >= 5 and (y - (centre_y - radius)) % (2 + band // 3) == 0
        if gap:
            continue
        for x in range(centre_x - span, centre_x + span + 1):
            # The ridge stands in front of the sun, so the sun is cut where
            # the towers are: a thing in front of another thing replaces it
            # rather than adding to it.
            if y >= tops[x]:
                continue
            edge = abs(x - centre_x) > span - 1 or y <= centre_y - radius + 1
            canvas.put(x, y, SUN_BAND if edge else SUN)


def draw_ridge(canvas: Canvas, towers: tuple[tuple[int, int, int], ...]) -> None:
    """A ridge of towers in front of the sun, with a few windows lit."""
    windows = {
        0: (2,),
        6: (3, 6),
        13: (2, 5, 8),
        20: (2,),
        29: (3, 7),
        33: (2,),
        44: (2, 5),
        49: (3,),
        53: (2, 6, 9),
        59: (2,),
    }
    for left, width, height in towers:
        top = HORIZON - height
        canvas.rect(left, top, width, height, RIDGE)
        # A rim along the top edge: the light is behind the ridge.
        canvas.rect(left, top, width, 1, RIDGE_RIM)
        for row in windows.get(left, ()):
            column = left + (row % max(width - 1, 1))
            line = top + 1 + (row // max(width - 1, 1)) * 2
            canvas.put(column, line, WINDOW)


def draw_ground(canvas: Canvas) -> None:
    """The ground: one line, the horizon the ridge stands on."""
    for x in range(SCENE_WIDTH):
        canvas.put(x, HORIZON, GROUND)
        canvas.put(x, HORIZON + 1, GROUND * 0.5)


def draw_signal(canvas: Canvas) -> None:
    """A mast on the ridge with a lamp on it: the one moving thing."""
    x = 40
    canvas.rect(x, HORIZON - 14, 1, 14, RIDGE)
    canvas.rect(x - 2, HORIZON - 14, 5, 1, RIDGE)
    canvas.put(x, HORIZON - 16, SIGNAL)
    canvas.put(x, HORIZON - 15, SIGNAL)
    canvas.put(x - 1, HORIZON - 13, RIDGE_RIM)
    canvas.put(x + 1, HORIZON - 13, RIDGE_RIM)


def to_svg(canvas: Canvas) -> str:
    """Render the canvas as SVG: one path per opacity, one subpath per run.

    The paths are black and transparent. A mask reads the opacity of what it
    covers and ignores its colour, so the file carries no palette at all.
    """
    header = (
        "  <!-- The skin's own default mark for a post with no picture of its own."
        " A pixel horizon, drawn on a %dx%d grid of whole pixels; every edge is"
        " on the grid. An alpha mask, not a picture: it carries no colour, and"
        " the ink that fills it is the theme's own. -->" % (FRAME_WIDTH, FRAME_HEIGHT)
    )
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d"'
        % (FRAME_WIDTH, FRAME_HEIGHT, FRAME_WIDTH * 8, FRAME_HEIGHT * 8),
        '     shape-rendering="crispEdges" preserveAspectRatio="xMidYMid meet"',
        '     role="img" aria-label="A pixel-art horizon at night">',
        header,
    ]
    runs: dict[float, list[str]] = {}
    for y, row in enumerate(canvas.pixels):
        x = 0
        while x < len(row):
            opacity = row[x]
            if opacity <= 0.0:
                x += 1
                continue
            run = 1
            while x + run < len(row) and row[x + run] == opacity:
                run += 1
            runs.setdefault(opacity, []).append("M%d %dh%dv1h-%dz" % (x, y, run, run))
            x += run
    for opacity, parts in runs.items():
        lines.append('  <path fill="#000" fill-opacity="%s" d="%s"/>' % (opacity, "".join(parts)))
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def main() -> int:
    towers = (
        (0, 5, 4),
        (6, 3, 7),
        (10, 2, 3),
        (13, 6, 9),
        (20, 3, 5),
        (24, 4, 2),
        (29, 3, 10),
        (33, 2, 6),
        (44, 4, 8),
        (49, 3, 5),
        (53, 5, 11),
        (59, 4, 6),
    )
    scene = Canvas(SCENE_WIDTH, SCENE_HEIGHT)
    tops = ridge_tops(towers)
    draw_stars(scene)
    draw_sun(scene, tops)
    draw_ridge(scene, towers)
    draw_ground(scene)
    draw_signal(scene)

    frame = Canvas(FRAME_WIDTH, FRAME_HEIGHT)
    frame.blit(scene, SCENE_X, SCENE_Y)
    OUT.write_text(to_svg(frame))
    print("%s (%d bytes)" % (OUT, OUT.stat().st_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

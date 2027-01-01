"""Regenerate the README and manual figures from HullForm itself.

    python scripts/figures/make_figures.py            # from the committed example builds
    python scripts/figures/make_figures.py --build    # rebuild the three examples first

Renders come from the STL of each example build (examples/<name>/hull.stl, or
a fresh `hullform build` with --build); the section and transom plots evaluate
the HullForm section law and the transom target of the packaged monohull.
Writes:

  examples/<name>/hull.png                      README example table
  assets/hullform-configurations.png            README and manual overview
  docs/manual/figures/render_<name>.png         manual plates (transparent)
  docs/manual/figures/configurations.png
  docs/manual/figures/section_parameter_effects.png
  docs/manual/figures/transom_exponent.png

The docs/manual/figures files are written only where the manual source is
present; a checkout with the PDF manual alone gets the README figures.

Presentation only. Dependencies: numpy, matplotlib, PyYAML and HullForm.
"""

from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import yaml  # noqa: E402
from matplotlib import font_manager  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hullrender import Camera, corner_normals, hexrgb, lin_to_srgb, load_stl, render  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "src" / "hullform" / "examples"
FIGURES = ROOT / "docs" / "manual" / "figures"
NAMES = ("monohull", "catamaran", "trimaran")
TITLES = {"monohull": "Monohull", "catamaran": "Catamaran", "trimaran": "Compact trimaran"}

# Manual palette (the colours of the HullForm manual).
C = dict(navy="#15324A", blue="#266D91", teal="#2A8C82", gray="#5D6872", light="#F3F6F8",
         ink="#25313B", line="#D5DEE5", muted="#667582", amber="#B9812C")
HULL, HULL_BELOW = "#C9D3DB", "#8FB3C2"
AMA, AMA_BELOW = "#CFDFDC", "#86B9B1"
LIGHTS = [((-0.55, 0.75, 0.55), 1.10, 0.30), ((0.7, -0.35, 0.45), 0.40, 0.10),
          ((0.0, -1.0, 0.25), 0.30, 0.0)]


def setup_fonts() -> None:
    """Latin Modern Sans (the manual font) when a TeX installation provides it."""
    for directory in ("/usr/share/texmf/fonts/opentype/public/lm",
                      "/usr/share/texlive/texmf-dist/fonts/opentype/public/lm",
                      "/usr/local/texlive/texmf-dist/fonts/opentype/public/lm"):
        fonts = sorted(Path(directory).glob("lmsans*.otf"))
        if fonts:
            for font in fonts:
                font_manager.fontManager.addfont(str(font))
            plt.rcParams["font.family"] = "Latin Modern Sans"
            break
    plt.rcParams["mathtext.fontset"] = "cm"


def hull_data(name: str) -> list[dict]:
    document = yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))
    return document["assembly"]["hulls"]


def build_examples(work: Path) -> dict[str, Path]:
    stls = {}
    for name in NAMES:
        out = work / name
        subprocess.run([sys.executable, "-m", "hullform.cli", "build", str(EXAMPLES / f"{name}.yaml"),
                        "--output", str(out), "--quiet"], check=True)
        stls[name] = out / "hull.stl"
    return stls


# ------------------------------------------------------------------ renders
def fit_camera(verts, azimuth, elevation, fov, width, height, margin=0.06):
    """Perspective camera looking at the hull from (azimuth, elevation), framed to fit."""
    lo, hi = verts.min(0), verts.max(0)
    target = 0.5 * (lo + hi)
    a, e = math.radians(azimuth), math.radians(elevation)
    direction = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    distance = 2.0 * float(np.linalg.norm(hi - lo))
    shift = (0.0, 0.0)
    for _ in range(6):
        cam = Camera(target + distance * direction, target, fov, width, height)
        x, y, _ = cam.project(verts)
        span = max((x.max() - x.min()) / (width * (1 - 2 * margin)),
                   (y.max() - y.min()) / (height * (1 - 2 * margin)))
        distance *= span
        shift = ((width / 2 - 0.5 * (x.max() + x.min())) / width,
                 (height / 2 - 0.5 * (y.max() + y.min())) / height)
    return Camera(target + distance * direction, target, fov, width, height, shift=shift)


def render_hull(stl: Path, name: str, width: int, height: int) -> np.ndarray:
    """Straight-alpha RGBA float image of one example, viewed from above the port bow."""
    verts, tris = load_stl(stl)
    normals, _ = corner_normals(verts, tris)
    hulls = hull_data(name)
    draft = float(hulls[0]["geometry"]["principal_dimensions"]["design_draft"])
    style = dict(hull=HULL, hull_below=HULL_BELOW, draft=draft, wl_color=C["blue"],
                 stations=[], lights=LIGHTS)
    if name == "trimaran":   # amas in teal: triangles outside the centre hull's beam
        half_beam = 0.5 * float(hulls[0]["geometry"]["principal_dimensions"]["beam"])
        ama = np.abs(verts[tris].mean(1)[:, 1]) > half_beam + 0.2
        style["tri_hull"] = np.where(ama[:, None], hexrgb(AMA), hexrgb(HULL))
        style["tri_below"] = np.where(ama[:, None], hexrgb(AMA_BELOW), hexrgb(HULL_BELOW))
    length = float(verts[:, 0].max() - verts[:, 0].min())
    x0 = float(verts[:, 0].min())
    if name == "monohull":
        style["stations"] = [x0 + i * length / 10 for i in range(1, 10)]
    camera = fit_camera(verts, 35.0, 20.0, 20.0, width, height)
    color, alpha = render(camera, verts, tris, normals, style, ss=2)
    straight = np.where(alpha[..., None] > 1e-6, color / np.maximum(alpha[..., None], 1e-6), 0.0)
    return np.dstack([lin_to_srgb(straight), alpha])


def save_rgba(image: np.ndarray, path: Path, background: str | None = None) -> None:
    rgb, alpha = image[..., :3], image[..., 3:]
    if background is not None:
        rgb = rgb * alpha + hexrgb(background) * (1 - alpha)
        plt.imsave(path, np.clip(rgb, 0, 1))
    else:
        plt.imsave(path, np.clip(np.dstack([rgb, alpha[..., 0]]), 0, 1))


def trim(image: np.ndarray, pad: int = 12) -> np.ndarray:
    """Crop a straight-alpha RGBA image to its visible content."""
    rows = np.flatnonzero(image[..., 3].max(1) > 0.01)
    cols = np.flatnonzero(image[..., 3].max(0) > 0.01)
    r0, r1 = max(rows[0] - pad, 0), min(rows[-1] + pad + 1, image.shape[0])
    c0, c1 = max(cols[0] - pad, 0), min(cols[-1] + pad + 1, image.shape[1])
    return image[r0:r1, c0:c1]


def overview(renders: dict[str, np.ndarray], path: Path) -> None:
    captions = {
        "monohull": "One 25 m round-bilge hull\n16 design coordinates",
        "catamaran": "Two 18 m demihulls, 10 m apart\n20 design coordinates",
        "trimaran": "23.25 m centre hull, two 9.30 m amas\n37 design coordinates",
    }
    fig = plt.figure(figsize=(15, 4.4), dpi=160, facecolor="white")
    for index, name in enumerate(NAMES):
        ax = fig.add_axes([0.015 + index * 0.33, 0.24, 0.31, 0.72])
        ax.imshow(np.clip(renders[name], 0, 1))
        ax.set_axis_off()
        fig.text(0.17 + index * 0.33, 0.135, TITLES[name], ha="center", va="center",
                 fontsize=17, fontweight="bold", color=C["navy"])
        fig.text(0.17 + index * 0.33, 0.055, captions[name], ha="center", va="center",
                 fontsize=11.5, color=C["gray"], linespacing=1.35)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


# ------------------------------------------------------------------ plots
def style_axes(ax) -> None:
    ax.grid(True, color=C["line"], lw=0.7)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(C["muted"])
    ax.tick_params(colors=C["muted"], labelsize=9)
    ax.set_axisbelow(True)


def section_effects(path: Path) -> None:
    from hullform.geometry.surface_fairing import analytic_side_point

    hull = hull_data("monohull")[0]["geometry"]
    nominal = dict(hull["section"]["symmetric"])
    colors = (C["blue"], C["teal"], C["amber"])
    panels = (("Section fullness", "fullness", r"f_S", (1.8, 2.2, 2.6), ""),
              ("Deadrise", "deadrise_angle", r"\beta", (4.0, 8.0, 12.0), r"^\circ"),
              ("Flare", "flare_angle", r"\phi", (4.0, 8.0, 12.0), r"^\circ"))
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 3.6), dpi=200, sharey=True)
    t = np.linspace(0.0, 1.0, 241)
    for ax, (title, key, symbol, values, unit) in zip(axes, panels, strict=True):
        for value, color in zip(values, colors, strict=True):
            section = dict(nominal, **{key: value})
            geometry = {"principal_dimensions": hull["principal_dimensions"],
                        "longitudinal_shape": hull["longitudinal_shape"],
                        "section": {"port": section}}
            points = np.array([analytic_side_point(geometry, "port", 0.5, s) for s in t])
            label = f"${symbol} = {value:g}{unit}$" + ("  (nominal)" if value == nominal[key] else "")
            ax.plot(points[:, 1], points[:, 2], color=color, lw=1.8, label=label)
        ax.set_title(title, color=C["navy"], fontsize=12, fontweight="bold")
        ax.set_xlabel("half-breadth $y$ [m]", color=C["muted"], fontsize=10)
        ax.set_aspect("equal")
        style_axes(ax)
        ax.legend(frameon=False, fontsize=9, loc="upper left", labelcolor=C["ink"])
    axes[0].set_ylabel("height $z$ [m]", color=C["muted"], fontsize=10)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def transom_exponent(path: Path) -> None:
    dims = hull_data("monohull")[0]["geometry"]["principal_dimensions"]
    stern = hull_data("monohull")[0]["geometry"]["stern"]
    a = 0.5 * float(dims["beam"]) * float(stern["transom_width_ratio"])
    depth, bottom = float(dims["depth"]), float(dims["design_draft"])
    theta = np.linspace(0.0, math.pi / 2, 400)
    fig, ax = plt.subplots(figsize=(6.4, 2.9), dpi=200)
    for exponent, color in zip((2.0, 4.0, 6.0), (C["blue"], C["teal"], C["amber"]), strict=True):
        y = a * np.sin(theta) ** (2 / exponent)
        z = depth - (depth - bottom) * np.cos(theta) ** (2 / exponent)
        label = f"$n_T = {exponent:g}$" + ("  (examples)" if exponent == 4.0 else "")
        ax.plot(np.concatenate([-y[::-1], y]), np.concatenate([z[::-1], z]), color=color, lw=1.8, label=label)
    ax.axhline(bottom, color=C["blue"], lw=0.8, ls=(0, (4, 3)))
    ax.text(0.0, bottom - 0.05, "transom bottom at the design draft $T$", color=C["blue"], fontsize=9,
            ha="center", va="top")
    ax.set_ylim(bottom - 0.35, depth + 0.08)
    ax.set_xlabel("$y$ [m]", color=C["muted"], fontsize=10)
    ax.set_ylabel("$z$ [m]", color=C["muted"], fontsize=10)
    ax.set_aspect("equal")
    style_axes(ax)
    ax.legend(frameon=False, fontsize=9, loc="upper center", ncol=3, labelcolor=C["ink"])
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--build", action="store_true", help="rebuild the three examples first")
    args = parser.parse_args()
    setup_fonts()
    work = Path(tempfile.mkdtemp(prefix="hullform-figures-"))
    try:
        stls = build_examples(work) if args.build else {n: ROOT / "examples" / n / "hull.stl" for n in NAMES}
        manual = FIGURES.is_dir()
        renders = {}
        for name in NAMES:
            image = render_hull(stls[name], name, 1800, 900)
            image = trim(image)
            if manual:
                save_rgba(image, FIGURES / f"render_{name}.png")
            save_rgba(trim(render_hull(stls[name], name, 900, 450)), ROOT / "examples" / name / "hull.png", "#FFFFFF")
            renders[name] = image[..., :3] * image[..., 3:] + (1 - image[..., 3:])
        overview(renders, ROOT / "assets" / "hullform-configurations.png")
        if manual:
            shutil.copyfile(ROOT / "assets" / "hullform-configurations.png", FIGURES / "configurations.png")
            section_effects(FIGURES / "section_parameter_effects.png")
            transom_exponent(FIGURES / "transom_exponent.png")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("Figures written.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Show an open-ended hollow cylinder in 3D and render a dimensioned SVG.

The default 17 mm outside diameter is 7 mm wall + 3 mm bore + 7 mm wall.
Use --diameter-kind inner if the supplied diameter describes the bore.
"""

from __future__ import annotations

import argparse
from html import escape
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Circle
import numpy as np


MM_PER_FOOT = 304.8
DEFAULT_BORE_MM = 3.0
DEFAULT_WALL_MM = 7.0
DEFAULT_OUTER_DIAMETER_MM = DEFAULT_BORE_MM + 2 * DEFAULT_WALL_MM
SVG_WIDTH = 1180
SVG_HEIGHT = 1900


def number(value: float) -> str:
    """Format SVG coordinates compactly."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def model_dimensions(height_ft: float, diameter_mm: float, diameter_kind: str,
                     wall_mm: float) -> tuple[float, float, float]:
    """Return length, outside diameter, and bore diameter in millimetres."""
    height_mm = height_ft * MM_PER_FOOT
    if diameter_kind == "outer":
        outer_diameter_mm = diameter_mm
        inner_diameter_mm = outer_diameter_mm - 2.0 * wall_mm
    else:
        inner_diameter_mm = diameter_mm
        outer_diameter_mm = inner_diameter_mm + 2.0 * wall_mm

    if height_mm <= 0:
        raise ValueError("height must be greater than zero")
    if wall_mm <= 0:
        raise ValueError("wall thickness must be greater than zero")
    if inner_diameter_mm <= 0:
        raise ValueError(
            "the outside diameter must exceed twice the radial wall thickness; "
            "check --diameter-kind or the supplied dimensions"
        )
    return height_mm, outer_diameter_mm, inner_diameter_mm


def plot_cylinder(height_mm: float, outer_diameter_mm: float,
                  inner_diameter_mm: float) -> None:
    """Open a rotatable 3D view alongside a true-proportion end section."""
    outer_radius = outer_diameter_mm / 2.0
    inner_radius = inner_diameter_mm / 2.0
    wall_mm = outer_radius - inner_radius
    theta, z = np.meshgrid(np.linspace(0, 2 * np.pi, 96),
                           np.linspace(0, height_mm, 16))
    rim_theta, rim_radius = np.meshgrid(np.linspace(0, 2 * np.pi, 96),
                                        np.linspace(inner_radius, outer_radius, 6))

    fig = plt.figure(figsize=(11, 7))
    ax = fig.add_subplot(121, projection="3d")

    # Transparency exposes the through-bore while the two annular ends stay open.
    for radius, color, alpha in (
        (outer_radius, "#aeb9bd", 0.65),
        (inner_radius, "#46545c", 0.5),
    ):
        ax.plot_surface(radius * np.cos(theta), radius * np.sin(theta), z,
                        color=color, alpha=alpha, linewidth=0, shade=True)
    rim_x = rim_radius * np.cos(rim_theta)
    rim_y = rim_radius * np.sin(rim_theta)
    ring_theta = np.linspace(0, 2 * np.pi, 96)
    for end_z in (0, height_mm):
        ax.plot_surface(rim_x, rim_y, np.full_like(rim_x, end_z),
                        color="#79868a", alpha=0.9, linewidth=0, shade=True)
        for radius in (inner_radius, outer_radius):
            ax.plot(radius * np.cos(ring_theta), radius * np.sin(ring_theta),
                    np.full_like(ring_theta, end_z), color="#344047", linewidth=1)

    ax.set(xlim=(-outer_radius, outer_radius),
           ylim=(-outer_radius, outer_radius), zlim=(0, height_mm))
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_zticks([0, height_mm], ["0", f"{height_mm:g} mm"])
    ax.grid(False)
    ax.set_box_aspect((outer_diameter_mm, outer_diameter_mm, height_mm))
    ax.set_proj_type("ortho")
    ax.view_init(elev=28, azim=-60)
    ax.set_title("3D view (true proportions)")

    section = fig.add_subplot(122)
    section.add_patch(Circle((0, 0), outer_radius, facecolor="#aeb9bd",
                             edgecolor="#46545c", linewidth=1.5))
    section.add_patch(Circle((0, 0), inner_radius, facecolor="white",
                             edgecolor="#46545c", linewidth=1.5))
    dimension_y = -outer_radius * 1.15
    edges = (-outer_radius, -inner_radius, inner_radius, outer_radius)
    for edge in edges:
        section.plot((edge, edge), (-outer_radius, dimension_y - 0.2),
                     color="#46545c", linewidth=0.8)
    for left, right, label in zip(edges, edges[1:],
                                  (f"{wall_mm:g} mm", f"{inner_diameter_mm:g} mm",
                                   f"{wall_mm:g} mm")):
        section.annotate("", xy=(left, dimension_y), xytext=(right, dimension_y),
                         arrowprops={"arrowstyle": "<->", "color": "#46545c",
                                     "linewidth": 1})
        section.text((left + right) / 2, dimension_y - 0.35, label,
                     ha="center", va="top")
    section.set(xlim=(-outer_radius * 1.3, outer_radius * 1.3),
                ylim=(-outer_radius * 1.45, outer_radius * 1.3),
                title="Open end (true proportions)")
    section.set_aspect("equal")
    section.axis("off")

    fig.suptitle(
        f"Hollow cylinder  |  length {height_mm:g} mm  |  outside Ø {outer_diameter_mm:g} mm"
        f" = {wall_mm:g} + {inner_diameter_mm:g} + {wall_mm:g} mm"
    )
    fig.text(0.5, 0.035, "Drag the 3D view to rotate; scroll to zoom.", ha="center")
    plt.tight_layout(rect=(0, 0.06, 1, 0.9))
    plt.show()


def build_svg(height_ft: float, diameter_mm: float, diameter_kind: str,
              wall_mm: float) -> str:
    height_mm, outer_diameter_mm, inner_diameter_mm = model_dimensions(
        height_ft, diameter_mm, diameter_kind, wall_mm
    )

    # The side elevation uses a fixed vertical scale, preserving the very long
    # 5 ft / 17 mm aspect ratio. The end section has its own labelled 10x scale.
    side_scale = min(0.88, 1330.0 / height_mm)
    tube_height_px = height_mm * side_scale
    tube_top_y = 360.0
    tube_bottom_y = tube_top_y + tube_height_px
    center_x = 350.0
    outer_r = outer_diameter_mm * side_scale / 2.0
    inner_r = inner_diameter_mm * side_scale / 2.0
    outer_ry = max(outer_r * 0.34, 1.0)
    inner_ry = max(inner_r * 0.34, 0.45)

    def point(x: float, y: float) -> str:
        return f"{number(x)},{number(y)}"

    # Front half of the outer cylinder is shown as the long side elevation.
    side_path = (
        f"M {point(center_x + outer_r, tube_top_y)} "
        f"C {point(center_x + outer_r * 0.552, tube_top_y + outer_ry)} "
        f"{point(center_x - outer_r * 0.552, tube_top_y + outer_ry)} "
        f"{point(center_x - outer_r, tube_top_y)} "
        f"L {point(center_x - outer_r, tube_bottom_y)} "
        f"C {point(center_x - outer_r * 0.552, tube_bottom_y + outer_ry)} "
        f"{point(center_x + outer_r * 0.552, tube_bottom_y + outer_ry)} "
        f"{point(center_x + outer_r, tube_bottom_y)} Z"
    )
    bottom_opening = (
        f"M {point(center_x - outer_r, tube_bottom_y)} "
        f"C {point(center_x - outer_r * 0.552, tube_bottom_y + outer_ry)} "
        f"{point(center_x + outer_r * 0.552, tube_bottom_y + outer_ry)} "
        f"{point(center_x + outer_r, tube_bottom_y)}"
    )

    # The top annulus is constructed as a compound path. The open centre reveals
    # a short section of the inner wall and the dark through-bore.
    outer_ellipse = (
        f"M {point(center_x - outer_r, tube_top_y)} "
        f"A {number(outer_r)},{number(outer_ry)} 0 1 0 "
        f"{point(center_x + outer_r, tube_top_y)} "
        f"A {number(outer_r)},{number(outer_ry)} 0 1 0 "
        f"{point(center_x - outer_r, tube_top_y)} Z"
    )
    inner_ellipse = (
        f"M {point(center_x - inner_r, tube_top_y)} "
        f"A {number(inner_r)},{number(inner_ry)} 0 1 0 "
        f"{point(center_x + inner_r, tube_top_y)} "
        f"A {number(inner_r)},{number(inner_ry)} 0 1 0 "
        f"{point(center_x - inner_r, tube_top_y)} Z"
    )
    bore_depth = min(74.0, tube_height_px * 0.16)
    bore_wall = (
        f"M {point(center_x - inner_r, tube_top_y)} "
        f"C {point(center_x - inner_r * 0.552, tube_top_y - inner_ry)} "
        f"{point(center_x + inner_r * 0.552, tube_top_y - inner_ry)} "
        f"{point(center_x + inner_r, tube_top_y)} "
        f"L {point(center_x + inner_r, tube_top_y + bore_depth)} "
        f"C {point(center_x + inner_r * 0.552, tube_top_y + bore_depth - inner_ry)} "
        f"{point(center_x - inner_r * 0.552, tube_top_y + bore_depth - inner_ry)} "
        f"{point(center_x - inner_r, tube_top_y + bore_depth)} Z"
    )

    detail_cx, detail_cy = 855.0, 575.0
    detail_scale = 10.0  # px per mm, stated beside the section drawing
    detail_outer_r = outer_diameter_mm * detail_scale / 2.0
    detail_inner_r = inner_diameter_mm * detail_scale / 2.0
    detail_max_r = 112.0
    # Keep the circular detail inside its panel while retaining true proportions.
    if detail_outer_r > detail_max_r:
        detail_scale *= detail_max_r / detail_outer_r
        detail_outer_r = outer_diameter_mm * detail_scale / 2.0
        detail_inner_r = inner_diameter_mm * detail_scale / 2.0

    height_label = f"{height_ft:g} ft  /  {height_mm:,.0f} mm"
    diameter_label = f"{outer_diameter_mm:g} mm outside diameter"
    bore_label = f"{inner_diameter_mm:g} mm inside diameter (bore)"
    diameter_kind_label = "outside" if diameter_kind == "outer" else "inside"

    svg = f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{SVG_WIDTH}" height="{SVG_HEIGHT}"
     viewBox="0 0 {SVG_WIDTH} {SVG_HEIGHT}" role="img"
     aria-labelledby="title description">
  <title id="title">Open-ended hollow cylinder, dimensioned</title>
  <desc id="description">A {height_label} hollow cylinder with {wall_mm:g} millimetre radial wall thickness, {diameter_label}, and {bore_label}.</desc>
  <defs>
    <linearGradient id="tube" x1="0" x2="1" y1="0" y2="0">
      <stop offset="0" stop-color="#aaa99e"/>
      <stop offset="0.45" stop-color="#e0ded3"/>
      <stop offset="1" stop-color="#b9b7aa"/>
    </linearGradient>
    <marker id="arrow" markerWidth="8" markerHeight="8" refX="4" refY="4"
            orient="auto-start-reverse" markerUnits="strokeWidth">
      <path d="M 0 0 L 8 4 L 0 8 z" fill="#a35f25"/>
    </marker>
    <style>
      text {{ font-family: Inter, 'Segoe UI', Arial, sans-serif; fill: #292c2b; }}
      .eyebrow {{ font-size: 15px; letter-spacing: 3px; fill: #95602f; }}
      .title {{ font-size: 36px; font-weight: 650; letter-spacing: 1px; }}
      .subtitle {{ font-size: 17px; fill: #656762; }}
      .section {{ font-size: 15px; font-weight: 650; letter-spacing: 2px; }}
      .label {{ font-size: 16px; }}
      .small {{ font-size: 13px; fill: #646761; }}
      .value {{ font-size: 23px; font-weight: 600; }}
      .fine {{ fill: none; stroke: #555954; stroke-width: 1.2; }}
      .guide {{ fill: none; stroke: #aaa99e; stroke-width: 1; }}
      .dimension {{ fill: none; stroke: #a35f25; stroke-width: 1.6; }}
      .panel {{ fill: #faf9f5; stroke: #d2d0c6; stroke-width: 1.2; }}
    </style>
  </defs>
  <rect width="100%" height="100%" fill="#f4f2eb"/>
  <path d="M 60 62 H 1120" stroke="#c9c6ba" stroke-width="1"/>
  <text x="60" y="48" class="eyebrow">DIMENSIONED FORM STUDY  /  A</text>
  <text x="60" y="112" class="title">HOLLOW CYLINDER</text>
  <text x="60" y="148" class="subtitle">Open-ended circular tube · constant radial wall thickness</text>
  <path d="M 60 184 H 1120" stroke="#c9c6ba" stroke-width="1"/>

  <!-- Tube side elevation -->
  <text x="95" y="245" class="section">SIDE ELEVATION</text>
  <text x="95" y="270" class="small">Length shown at proportional scale</text>
  <path d="{bore_wall}" fill="#55534e" opacity="0.9"/>
  <ellipse cx="{number(center_x)}" cy="{number(tube_top_y + bore_depth)}"
           rx="{number(inner_r)}" ry="{number(inner_ry)}" fill="#262927"/>
  <path d="{side_path}" fill="url(#tube)" stroke="#66665f" stroke-width="1.4"/>
  <path d="{outer_ellipse}" fill="#d9d6c9" fill-rule="evenodd"
        stroke="#66665f" stroke-width="1.4"/>
  <path d="{inner_ellipse}" fill="none" stroke="#454640" stroke-width="1.1"/>
  <path d="{bottom_opening}" class="fine" stroke-dasharray="4 4"/>

  <!-- Overall length dimension -->
  <line x1="212" y1="{number(tube_top_y)}" x2="212" y2="{number(tube_bottom_y)}"
        class="dimension" marker-start="url(#arrow)" marker-end="url(#arrow)"/>
  <line x1="220" y1="{number(tube_top_y)}" x2="{number(center_x - outer_r - 10)}"
        y2="{number(tube_top_y)}" class="guide"/>
  <line x1="220" y1="{number(tube_bottom_y)}" x2="{number(center_x - outer_r - 10)}"
        y2="{number(tube_bottom_y)}" class="guide"/>
  <text x="95" y="{number((tube_top_y + tube_bottom_y) / 2 - 12)}" class="section">LENGTH</text>
  <text x="95" y="{number((tube_top_y + tube_bottom_y) / 2 + 22)}" class="value">{escape(height_label)}</text>
  <text x="95" y="{number((tube_top_y + tube_bottom_y) / 2 + 48)}" class="small">axis direction</text>

  <!-- End section and wall thickness detail -->
  <rect x="600" y="220" width="520" height="700" rx="2" class="panel"/>
  <text x="635" y="270" class="section">END SECTION</text>
  <text x="635" y="296" class="small">Circular section · proportions preserved</text>
  <line x1="{number(detail_cx - detail_outer_r)}" y1="420"
        x2="{number(detail_cx + detail_outer_r)}" y2="420"
        class="dimension" marker-start="url(#arrow)" marker-end="url(#arrow)"/>
  <line x1="{number(detail_cx - detail_outer_r)}" y1="420"
        x2="{number(detail_cx - detail_outer_r)}" y2="{number(detail_cy - detail_outer_r - 5)}" class="guide"/>
  <line x1="{number(detail_cx + detail_outer_r)}" y1="420"
        x2="{number(detail_cx + detail_outer_r)}" y2="{number(detail_cy - detail_outer_r - 5)}" class="guide"/>
  <text x="{number(detail_cx)}" y="402" text-anchor="middle" class="label">{escape(diameter_label)}</text>
  <circle cx="{number(detail_cx)}" cy="{number(detail_cy)}" r="{number(detail_outer_r)}"
          fill="#c8c5b9" stroke="#55564f" stroke-width="1.5"/>
  <circle cx="{number(detail_cx)}" cy="{number(detail_cy)}" r="{number(detail_inner_r)}"
          fill="#292d2b" stroke="#55564f" stroke-width="1.2"/>
  <line x1="{number(detail_cx + detail_inner_r)}" y1="{number(detail_cy)}"
        x2="{number(detail_cx + detail_outer_r)}" y2="{number(detail_cy)}"
        class="dimension" marker-start="url(#arrow)" marker-end="url(#arrow)"/>
  <path d="M {number(detail_cx + detail_outer_r + 7)},{number(detail_cy)} H 1012 V 620"
        class="dimension"/>
  <text x="1018" y="{number(detail_cy - 7)}" class="label">{wall_mm:g} mm</text>
  <text x="1018" y="{number(detail_cy + 15)}" class="small">radial wall</text>
  <path d="M {number(detail_cx + detail_inner_r)}, {number(detail_cy + detail_inner_r)} L 970 720 H 1012"
        class="guide"/>
  <text x="1018" y="716" class="label">{escape(bore_label)}</text>
  <text x="635" y="820" class="small">Section scale: {detail_scale:g} px/mm</text>
  <text x="635" y="848" class="small">Radial wall = (outside diameter − inside diameter) ÷ 2</text>
  <line x1="635" y1="878" x2="1085" y2="878" stroke="#d2d0c6"/>
  <text x="635" y="904" class="small">Wall thickness is radial, measured from bore to outside surface.</text>

  <!-- Dimension summary -->
  <rect x="600" y="970" width="520" height="370" rx="2" class="panel"/>
  <text x="635" y="1020" class="section">MODEL DIMENSIONS</text>
  <text x="635" y="1070" class="small">LENGTH</text>
  <text x="635" y="1105" class="value">{escape(height_label)}</text>
  <text x="635" y="1155" class="small">{diameter_kind_label.upper()} DIAMETER INPUT</text>
  <text x="635" y="1190" class="value">{diameter_mm:g} mm</text>
  <text x="635" y="1240" class="small">OUTSIDE DIAMETER  /  INSIDE DIAMETER</text>
  <text x="635" y="1275" class="label">{outer_diameter_mm:g} mm  /  {inner_diameter_mm:g} mm</text>
  <text x="635" y="1310" class="label">Wall thickness: {wall_mm:g} mm per side</text>

  <!-- End-state note -->
  <path d="M 95 1790 H 1120" stroke="#c9c6ba" stroke-width="1"/>
  <text x="95" y="1830" class="section">OPEN THROUGH-BORE</text>
  <text x="95" y="1857" class="small">No end caps · cylindrical wall is uniform along the full length.</text>
  <text x="1120" y="1830" text-anchor="end" class="small">SVG · vector output</text>
</svg>
'''
    return svg


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Show an interactive hollow cylinder and render a dimensioned SVG."
    )
    parser.add_argument("--height-ft", type=float, default=5.0,
                        help="cylinder length in feet (default: 5)")
    parser.add_argument("--diameter-mm", type=float, default=DEFAULT_OUTER_DIAMETER_MM,
                        help="specified diameter in millimetres (default: 17 = 7 + 3 + 7)")
    parser.add_argument("--diameter-kind", choices=("outer", "inner"),
                        default="outer",
                        help="whether --diameter-mm is the outside or inside diameter (default: outer)")
    parser.add_argument("--wall-mm", type=float, default=DEFAULT_WALL_MM,
                        help="radial wall thickness in millimetres (default: 7)")
    parser.add_argument("--output", type=Path, default=Path("hollow_cylinder.svg"),
                        help="SVG output path (default: hollow_cylinder.svg)")
    parser.add_argument("--no-show", action="store_true",
                        help="write only the SVG without opening the interactive plot")
    args = parser.parse_args()

    try:
        height_mm, outer_diameter, inner_diameter = model_dimensions(
            args.height_ft, args.diameter_mm, args.diameter_kind, args.wall_mm
        )
        svg = build_svg(args.height_ft, args.diameter_mm,
                        args.diameter_kind, args.wall_mm)
    except ValueError as error:
        parser.error(str(error))

    args.output.write_text(svg, encoding="utf-8")
    print(f"Rendered {args.output}")
    print(f"Height: {args.height_ft:g} ft ({height_mm:,.0f} mm)")
    print(f"Outside diameter: {outer_diameter:g} mm")
    print(f"Inside diameter: {inner_diameter:g} mm")
    print(f"Radial wall thickness: {args.wall_mm:g} mm")
    if not args.no_show:
        plot_cylinder(height_mm, outer_diameter, inner_diameter)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

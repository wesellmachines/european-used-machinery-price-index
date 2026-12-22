#!/usr/bin/env python3
"""Pure-Python SVG chart generator for European Used Machinery Price Index.

Reads only data/index.json (no DB, no matplotlib/numpy required) and generates
clean, accessible, light/dark-compatible SVG charts in charts/.
"""

from __future__ import annotations

import argparse
import html
import json
import math
from pathlib import Path
from typing import Any

# Clean, high-contrast palette readable on both GitHub light and dark themes
BG = "#ffffff"
BORDER = "#e2e8f0"
GRID = "#f1f5f9"
AXIS = "#94a3b8"
TEXT = "#0f172a"
MUTED = "#475569"
BRAND = "#0f4c81"       # industrial navy
ACCENT = "#d97706"      # safety amber
TEAL = "#0d9488"
SLATE_BAR = "#64748b"
LIGHT_BAND = "#bae6fd"
RED_NOTE = "#b91c1c"

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def esc(s: Any) -> str:
    return html.escape(str(s), quote=True)


def fmt_eur(v: float | int) -> str:
    if v >= 1_000_000:
        return f"€{v / 1_000_000:.1f}M"
    if v >= 1_000:
        return f"€{v / 1_000:.0f}k"
    return f"€{v:,.0f}"


def fmt_eur_exact(v: float | int) -> str:
    return f"€{round(v):,}"


def truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def svg_wrap(width: int, height: int, title: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="{esc(title)}" '
        f'style="font-family:{FONT};background:{BG};">\n'
        f'  <title>{esc(title)}</title>\n'
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="8" '
        f'fill="{BG}" stroke="{BORDER}" stroke-width="1"/>\n'
        f"{body}\n"
        f"</svg>\n"
    )


def svg_header(title: str, subtitle: str, x: int = 28) -> str:
    return (
        f'  <text x="{x}" y="34" font-size="18" font-weight="700" fill="{TEXT}">{esc(title)}</text>\n'
        f'  <text x="{x}" y="54" font-size="12" fill="{MUTED}">{esc(subtitle)}</text>\n'
    )


def svg_footer(text: str, width: int, height: int, x: int = 28) -> str:
    return (
        f'  <line x1="{x}" y1="{height - 32}" x2="{width - x}" y2="{height - 32}" stroke="{BORDER}" stroke-width="1"/>\n'
        f'  <text x="{x}" y="{height - 14}" font-size="10.5" fill="{MUTED}">{esc(text)}</text>\n'
    )


def chart_iqr_horizontal(
    items: list[dict[str, Any]],
    label_key: str,
    title: str,
    subtitle: str,
    footer: str,
    max_label_chars: int = 34,
) -> str:
    """Horizontal log-scale IQR bar + median dot chart (great for skewed EUR prices)."""
    w = 920
    row_h = 31
    top = 92
    bottom = 58
    h = top + len(items) * row_h + bottom
    left = 268
    right = 128
    plot_w = w - left - right

    all_vals = [x["p25_eur"] for x in items] + [x["p75_eur"] for x in items] + [x["median_eur"] for x in items]
    lo_exp = math.floor(math.log10(max(100, min(all_vals))))
    hi_exp = math.ceil(math.log10(max(all_vals) * 1.15))
    lo_log = math.log10(10 ** lo_exp)
    hi_log = math.log10(10 ** hi_exp)

    def x_pos(val: float) -> float:
        v = max(10 ** lo_exp, val)
        return left + (math.log10(v) - lo_log) / (hi_log - lo_log) * plot_w

    ticks: list[int] = []
    for exp in range(lo_exp, hi_exp + 1):
        for mult in (1, 2, 5):
            t = mult * (10 ** exp)
            if 10 ** lo_exp <= t <= 10 ** hi_exp:
                ticks.append(t)

    parts = [svg_header(title, subtitle)]
    # Legend
    lx = left
    parts.append(
        f'  <rect x="{lx}" y="68" width="22" height="10" rx="3" fill="{LIGHT_BAND}" stroke="{BRAND}" stroke-width="1"/>'
        f'  <text x="{lx + 28}" y="77" font-size="11" fill="{MUTED}">P25–P75 (IQR)</text>'
        f'  <circle cx="{lx + 135}" cy="73" r="4.5" fill="{ACCENT}" stroke="{BG}" stroke-width="1.5"/>'
        f'  <text x="{lx + 146}" y="77" font-size="11" fill="{MUTED}">Median EUR (NET, log scale)</text>'
    )

    # Vertical grid lines
    for t in ticks:
        tx = x_pos(t)
        parts.append(
            f'  <line x1="{tx:.1f}" y1="{top - 6}" x2="{tx:.1f}" y2="{top + len(items) * row_h}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'  <text x="{tx:.1f}" y="{top + len(items) * row_h + 16}" font-size="10.5" '
            f'fill="{MUTED}" text-anchor="middle">{esc(fmt_eur(t))}</text>'
        )

    for i, item in enumerate(items):
        cy = top + i * row_h + row_h / 2
        if i % 2 == 1:
            parts.append(
                f'  <rect x="20" y="{top + i * row_h}" width="{w - 40}" height="{row_h}" fill="#f8fafc"/>'
            )
        label = truncate(item[label_key], max_label_chars)
        parts.append(
            f'  <text x="{left - 12}" y="{cy + 4:.1f}" font-size="11.5" font-weight="500" '
            f'fill="{TEXT}" text-anchor="end">{esc(label)}</text>'
        )
        x1 = x_pos(item["p25_eur"])
        x2 = x_pos(item["p75_eur"])
        xm = x_pos(item["median_eur"])
        parts.append(
            f'  <rect x="{x1:.1f}" y="{cy - 6:.1f}" width="{max(2.0, x2 - x1):.1f}" height="12" '
            f'rx="3" fill="{LIGHT_BAND}" stroke="{BRAND}" stroke-width="1"/>'
        )
        parts.append(
            f'  <circle cx="{xm:.1f}" cy="{cy:.1f}" r="5" fill="{ACCENT}" stroke="{BG}" stroke-width="1.5"/>'
        )
        parts.append(
            f'  <text x="{w - right + 14}" y="{cy + 4:.1f}" font-size="11" font-weight="600" fill="{TEXT}">'
            f'{esc(fmt_eur_exact(item["median_eur"]))}</text>'
        )
        parts.append(
            f'  <text x="{w - 28}" y="{cy + 4:.1f}" font-size="10.5" fill="{MUTED}" text-anchor="end">'
            f'n={item["n"]}</text>'
        )

    parts.append(svg_footer(footer, w, h))
    return svg_wrap(w, h, title, "\n".join(parts))


def chart_depreciation(data: dict[str, Any]) -> str:
    """Multi-series depreciation index chart (Overall, Woodworking, Metalworking)."""
    w, h = 920, 440
    left, right, top, bottom = 72, 235, 92, 82
    plot_w = w - left - right
    plot_h = h - top - bottom

    bucket_order = ["0-5 yrs", "6-10 yrs", "11-15 yrs", "16-20 yrs", "21-30 yrs", "30+ yrs"]
    curves_to_plot = [
        ("All Industrial Machinery", BRAND, "2.8", "none"),
        ("Woodworking machinery", TEAL, "2.4", "none"),
        ("Metal processing machinery", ACCENT, "2.2", "6,4"),
    ]
    curve_map = {c["label"]: c for c in data["depreciation_curves"]}

    max_idx = 120.0
    for cname, *_ in curves_to_plot:
        c = curve_map.get(cname)
        if c:
            for b in c["buckets"]:
                max_idx = max(max_idx, b["index_base_100"])
    y_max = math.ceil(max_idx / 25.0) * 25.0

    def x_pos(i: int) -> float:
        return left + (i / (len(bucket_order) - 1)) * plot_w

    def y_pos(val: float) -> float:
        return top + (1.0 - val / y_max) * plot_h

    q = data["quarter"]
    parts = [
        svg_header(
            f"Relative Price Index by Machine Age ({q})",
            "Indexed to 0–5 yrs = 100 within each group (EUR NET asking prices). Note: asset-mix effects apply in Metalworking.",
        )
    ]

    # Grid & Y axis
    step = 50 if y_max >= 200 else 25
    for tick in range(0, int(y_max) + 1, step):
        ty = y_pos(tick)
        stroke = AXIS if tick == 100 else GRID
        dash = ' stroke-dasharray="4,3"' if tick == 100 else ""
        parts.append(f'  <line x1="{left}" y1="{ty:.1f}" x2="{left + plot_w}" y2="{ty:.1f}" stroke="{stroke}" stroke-width="1"{dash}/>')
        parts.append(f'  <text x="{left - 10}" y="{ty + 4:.1f}" font-size="11" fill="{MUTED}" text-anchor="end">{tick}</text>')

    # X axis labels
    for i, bl in enumerate(bucket_order):
        tx = x_pos(i)
        parts.append(f'  <line x1="{tx:.1f}" y1="{top}" x2="{tx:.1f}" y2="{top + plot_h}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'  <text x="{tx:.1f}" y="{top + plot_h + 22}" font-size="11" fill="{TEXT}" text-anchor="middle">{esc(bl)}</text>')

    parts.append(
        f'  <text x="18" y="{top + plot_h / 2:.1f}" font-size="11" fill="{MUTED}" '
        f'transform="rotate(-90 18 {top + plot_h / 2:.1f})" text-anchor="middle">Index (0–5 yrs = 100)</text>'
    )

    # Lines & points
    legend_y = top + 20
    for cname, color, stroke_w, dash in curves_to_plot:
        c = curve_map.get(cname)
        if not c:
            continue
        bmap = {b["age_bucket"]: b for b in c["buckets"]}
        pts = []
        for i, bl in enumerate(bucket_order):
            if bl in bmap:
                pts.append((x_pos(i), y_pos(bmap[bl]["index_base_100"]), bmap[bl]))
        if len(pts) >= 2:
            d = " ".join(f"{'M' if j == 0 else 'L'}{px:.1f},{py:.1f}" for j, (px, py, _) in enumerate(pts))
            dash_attr = f' stroke-dasharray="{dash}"' if dash != "none" else ""
            parts.append(f'  <path d="{d}" fill="none" stroke="{color}" stroke-width="{stroke_w}"{dash_attr}/>')
        for px, py, b in pts:
            parts.append(f'  <circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="{color}" stroke="{BG}" stroke-width="1.5"/>')
            # Annotate only Overall median values directly to stay clutter-free
            if cname == "All Industrial Machinery":
                dy = -11 if b["index_base_100"] < y_max - 20 else 17
                parts.append(
                    f'  <text x="{px:.1f}" y="{py + dy:.1f}" font-size="9.5" font-weight="600" '
                    f'fill="{color}" text-anchor="middle">{b["index_base_100"]:.0f}</text>'
                )

        # Legend entry on right side
        lx = left + plot_w + 20
        dash_attr = f' stroke-dasharray="{dash}"' if dash != "none" else ""
        parts.append(f'  <line x1="{lx}" y1="{legend_y}" x2="{lx + 24}" y2="{legend_y}" stroke="{color}" stroke-width="{stroke_w}"{dash_attr}/>')
        parts.append(f'  <circle cx="{lx + 12}" cy="{legend_y}" r="3.5" fill="{color}"/>')
        short_name = cname.replace(" machinery", "").replace("All Industrial Machinery", "All Machinery")
        parts.append(f'  <text x="{lx + 30}" y="{legend_y + 4}" font-size="11.5" font-weight="600" fill="{TEXT}">{esc(short_name)}</text>')
        parts.append(f'  <text x="{lx + 30}" y="{legend_y + 18}" font-size="10" fill="{MUTED}">n={c["total_n"]} · base {fmt_eur_exact(c["buckets"][0]["median_eur"])}</text>')
        legend_y += 48

    # Callout note explaining Metalworking 6-10 yr peak
    parts.append(
        f'  <rect x="{left + plot_w + 18}" y="{legend_y + 6}" width="198" height="74" rx="6" fill="#fffbeb" stroke="#fde68a"/>'
        f'  <text x="{left + plot_w + 28}" y="{legend_y + 24}" font-size="10.5" font-weight="700" fill="#92400e">Mix-effect note</text>'
        f'  <text x="{left + plot_w + 28}" y="{legend_y + 40}" font-size="9.8" fill="#78350f">Metalworking 6–10 yrs</text>'
        f'  <text x="{left + plot_w + 28}" y="{legend_y + 53}" font-size="9.8" fill="#78350f">reflects heavier CNC units</text>'
        f'  <text x="{left + plot_w + 28}" y="{legend_y + 66}" font-size="9.8" fill="#78350f">vs. smaller 0–5 yr tools.</text>'
    )

    parts.append(
        svg_footer(
            f"Source: WeSellMachines.com aggregated read-only snapshot ({q}, min n={data['methodology']['min_sample_size_n']}/bucket) · CC-BY-4.0",
            w,
            h,
        )
    )
    return svg_wrap(w, h, "Relative Price Index by Machine Age", "\n".join(parts))


def chart_quarterly_volume(data: dict[str, Any]) -> str:
    """Grouped bar chart of listings added vs marked sold per quarter."""
    vols = data["quarterly_volume"]
    w, h = 920, 390
    left, right, top, bottom = 58, 32, 92, 92
    plot_w = w - left - right
    plot_h = h - top - bottom

    max_v = max(max(v["listings_added"], v["listings_marked_sold"]) for v in vols)
    y_max = math.ceil(max_v / 50.0) * 50

    n_q = len(vols)
    group_w = plot_w / n_q
    bar_w = max(6.0, group_w * 0.34)

    def y_pos(val: float) -> float:
        return top + (1.0 - val / y_max) * plot_h

    q = data["quarter"]
    parts = [
        svg_header(
            f"Quarterly Listing Supply & Archived Sales ({vols[0]['quarter']} – {vols[-1]['quarter']})",
            "Active supply inflow vs. listings marked SOLD on WeSellMachines.com (public industrial machinery catalog).",
        )
    ]

    # Legend
    parts.append(
        f'  <rect x="{left}" y="68" width="12" height="10" rx="2" fill="{BRAND}"/>'
        f'  <text x="{left + 18}" y="77" font-size="11" fill="{MUTED}">Listings added</text>'
        f'  <rect x="{left + 115}" y="68" width="12" height="10" rx="2" fill="{ACCENT}"/>'
        f'  <text x="{left + 133}" y="77" font-size="11" fill="{MUTED}">Marked SOLD (2025-Q1 includes bulk archive sweep)</text>'
    )

    # Y grid
    for tick in range(0, y_max + 1, 50):
        ty = y_pos(tick)
        parts.append(f'  <line x1="{left}" y1="{ty:.1f}" x2="{left + plot_w}" y2="{ty:.1f}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'  <text x="{left - 8}" y="{ty + 4:.1f}" font-size="10.5" fill="{MUTED}" text-anchor="end">{tick}</text>')

    for i, v in enumerate(vols):
        gx = left + i * group_w + group_w / 2
        y_add = y_pos(v["listings_added"])
        y_sold = y_pos(v["listings_marked_sold"])
        parts.append(
            f'  <rect x="{gx - bar_w - 1:.1f}" y="{y_add:.1f}" width="{bar_w:.1f}" '
            f'height="{max(0, top + plot_h - y_add):.1f}" rx="2" fill="{BRAND}"/>'
        )
        parts.append(
            f'  <rect x="{gx + 1:.1f}" y="{y_sold:.1f}" width="{bar_w:.1f}" '
            f'height="{max(0, top + plot_h - y_sold):.1f}" rx="2" fill="{ACCENT}"/>'
        )
        if v["note"]:
            parts.append(
                f'  <text x="{gx + bar_w / 2:.1f}" y="{y_sold - 6:.1f}" font-size="9" font-weight="700" '
                f'fill="{RED_NOTE}" text-anchor="middle">sweep*</text>'
            )
        # X label rotated slightly for crisp readability
        parts.append(
            f'  <text x="{gx:.1f}" y="{top + plot_h + 16}" font-size="9.5" fill="{MUTED}" '
            f'text-anchor="end" transform="rotate(-38 {gx:.1f} {top + plot_h + 16})">{esc(v["quarter"])}</text>'
        )

    parts.append(
        svg_footer(
            f"*2025-Q1 spike ({data['summary']['market_liquidity']['sweep_quarter_2025_q1_sold_count']} units) reflects bulk archive cleanup. Source: WeSellMachines.com ({q}) · CC-BY-4.0",
            w,
            h,
        )
    )
    return svg_wrap(w, h, "Quarterly Listing Supply and Archived Sales", "\n".join(parts))


def chart_geography(data: dict[str, Any]) -> str:
    """Horizontal percentage share bar chart disclosing sample geography honestly."""
    countries = data["countries"]
    w = 920
    row_h = 38
    top = 92
    bottom = 58
    h = top + len(countries) * row_h + bottom
    left = 290
    right = 120
    plot_w = w - left - right

    q = data["quarter"]
    parts = [
        svg_header(
            f"Geographic Distribution of Sample ({q})",
            "Honest sample disclosure: listings are currently anchored in Poland (Central & Eastern Europe).",
        )
    ]

    for tick in (0, 25, 50, 75, 100):
        tx = left + (tick / 100.0) * plot_w
        parts.append(f'  <line x1="{tx:.1f}" y1="{top - 6}" x2="{tx:.1f}" y2="{top + len(countries) * row_h}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'  <text x="{tx:.1f}" y="{top + len(countries) * row_h + 16}" font-size="10.5" fill="{MUTED}" text-anchor="middle">{tick}%</text>')

    for i, c in enumerate(countries):
        cy = top + i * row_h + row_h / 2
        label = truncate(c["country_name"], 38)
        bw = max(3.0, (c["share_of_total_pct"] / 100.0) * plot_w)
        color = BRAND if c["country_iso"] == "PL" else (TEAL if c["country_iso"] == "DE" else SLATE_BAR)
        parts.append(f'  <text x="{left - 12}" y="{cy + 4:.1f}" font-size="11.5" font-weight="500" fill="{TEXT}" text-anchor="end">{esc(label)}</text>')
        parts.append(f'  <rect x="{left}" y="{cy - 9:.1f}" width="{bw:.1f}" height="18" rx="3" fill="{color}"/>')
        med_str = f" · med {fmt_eur_exact(c['median_eur'])}" if c.get("median_eur") else ""
        parts.append(
            f'  <text x="{left + bw + 8:.1f}" y="{cy + 4:.1f}" font-size="11" font-weight="600" fill="{TEXT}">'
            f'{c["share_of_total_pct"]:.2f}%</text>'
        )
        parts.append(
            f'  <text x="{w - 28}" y="{cy + 4:.1f}" font-size="10.5" fill="{MUTED}" text-anchor="end">'
            f'n={c["total_listings"]}{esc(med_str)}</text>'
        )

    parts.append(
        svg_footer(
            f"Total public sample n={data['summary']['total_public_listings']}. Price medians suppressed where n<{data['methodology']['min_sample_size_n']}. Source: WeSellMachines.com ({q}) · CC-BY-4.0",
            w,
            h,
        )
    )
    return svg_wrap(w, h, "Geographic Distribution of Sample", "\n".join(parts))


def chart_conditions(data: dict[str, Any]) -> str:
    """Bar chart showing asking-price median by machine condition vs operational baseline."""
    conds = data["conditions"]
    w, h = 920, 350
    left, right, top, bottom = 160, 140, 92, 62
    plot_w = w - left - right
    row_h = (h - top - bottom) / max(1, len(conds))
    max_med = max(c["median_eur"] for c in conds)
    x_max = math.ceil(max_med / 10000.0) * 10000

    labels = {
        "new": "New",
        "refurbished": "Refurbished",
        "operational": "Operational (1.00×)",
        "needs_repair": "Needs repair",
        "for_parts": "For parts",
    }
    q = data["quarter"]
    parts = [
        svg_header(
            f"Median Asking Price by Reported Condition ({q})",
            "EUR NET asking prices relative to 'operational' baseline. Small-n categories reflect machine-size mix.",
        )
    ]

    steps = 5
    for i in range(steps + 1):
        val = (x_max / steps) * i
        tx = left + (val / x_max) * plot_w
        parts.append(f'  <line x1="{tx:.1f}" y1="{top - 6}" x2="{tx:.1f}" y2="{h - bottom}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'  <text x="{tx:.1f}" y="{h - bottom + 18}" font-size="10.5" fill="{MUTED}" text-anchor="middle">{esc(fmt_eur(val))}</text>')

    for i, c in enumerate(conds):
        cy = top + i * row_h + row_h / 2
        bw = max(4.0, (c["median_eur"] / x_max) * plot_w)
        color = ACCENT if c["condition"] == "new" else (BRAND if c["condition"] == "operational" else SLATE_BAR)
        parts.append(f'  <text x="{left - 12}" y="{cy + 4:.1f}" font-size="12" font-weight="500" fill="{TEXT}" text-anchor="end">{esc(labels.get(c["condition"], c["condition"]))}</text>')
        parts.append(f'  <rect x="{left}" y="{cy - 13:.1f}" width="{bw:.1f}" height="26" rx="4" fill="{color}"/>')
        parts.append(
            f'  <text x="{w - right + 14}" y="{cy + 4:.1f}" font-size="11.5" font-weight="600" fill="{TEXT}">'
            f'{esc(fmt_eur_exact(c["median_eur"]))} ({c["ratio_vs_operational"]:.2f}×)</text>'
        )
        parts.append(
            f'  <text x="{w - 28}" y="{cy + 4:.1f}" font-size="10.5" fill="{MUTED}" text-anchor="end">n={c["n"]}</text>'
        )

    parts.append(
        svg_footer(
            f"Source: WeSellMachines.com ({q}, EUR NET ex-VAT, min n={data['methodology']['min_sample_size_n']}) · CC-BY-4.0",
            w,
            h,
        )
    )
    return svg_wrap(w, h, "Median Asking Price by Reported Condition", "\n".join(parts))


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate SVG charts from data/index.json")
    parser.add_argument("--input", default="data/index.json", help="Path to index.json")
    parser.add_argument("--out-dir", default="charts", help="Output directory for SVG files")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    q = data["quarter"]
    min_n = data["methodology"]["min_sample_size_n"]

    outputs = {
        "sector-median-prices.svg": chart_iqr_horizontal(
            data["sectors"],
            "sector_name",
            f"European Used Machinery Prices by Sector ({q})",
            f"Median & P25–P75 IQR in EUR (NET ex-VAT, log scale). {len(data['sectors'])} sectors with n ≥ {min_n}.",
            f"Source: WeSellMachines.com aggregated snapshot ({q}, n={data['summary']['priced_listings_included']} priced listings) · FX ECB {data['methodology']['fx_reference_date']} · CC-BY-4.0",
            max_label_chars=34,
        ),
        "top-categories-prices.svg": chart_iqr_horizontal(
            data["categories"][:15],
            "category_name",
            f"Top 15 Machinery Categories by Sample Size ({q})",
            f"Median & P25–P75 IQR in EUR (NET ex-VAT, log scale). Suppressed {data['summary']['categories_suppressed_low_n']} categories with n < {min_n}.",
            f"Source: WeSellMachines.com aggregated snapshot ({q}) · Asking prices (active + archived sold) · CC-BY-4.0",
            max_label_chars=34,
        ),
        "depreciation-curve.svg": chart_depreciation(data),
        "quarterly-volume.svg": chart_quarterly_volume(data),
        "geographic-distribution.svg": chart_geography(data),
        "condition-price-multiplier.svg": chart_conditions(data),
    }

    for fname, svg_text in outputs.items():
        path = out_dir / fname
        path.write_text(svg_text, encoding="utf-8")
        print(f"Generated {path} ({len(svg_text):,} bytes)")


if __name__ == "__main__":
    main()

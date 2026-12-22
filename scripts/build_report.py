#!/usr/bin/env python3
"""Generate CSV tables, immutable quarterly archive snapshot, and Markdown report from data/index.json."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Any


def fmt_eur(v: int | float | None) -> str:
    if v is None:
        return "—"
    return f"€{round(v):,}"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})


def build_report_md(data: dict[str, Any]) -> str:
    q = data["quarter"]
    s = data["summary"]
    m = data["methodology"]
    liq = s["market_liquidity"]
    ov = s["overall_price_stats"]
    act = s["active_price_stats"]
    sold = s["sold_price_stats"]
    dom_clean = liq["sold_with_duration_excl_2025_q1_sweep"]
    dom_all = liq["sold_with_duration_all"]

    lines: list[str] = [
        f"# European Used Industrial Machinery Price Index — {q}",
        "",
        f"> **Published:** {data['generated_at'][:10]} · **Maintainer:** [{data['source']['author']}](https://www.wesellmachines.com/marcin-bialczyk/) / [WeSellMachines.com](https://www.wesellmachines.com/) · **License:** CC-BY-4.0",
        "",
        "## Executive Summary",
        "",
        f"This report summarizes **{s['total_public_listings']:,}** anonymized public industrial machinery listings "
        f"(**{s['active_listings']:,}** active, **{s['sold_listings']:,}** archived sold) collected from "
        f"**[WeSellMachines.com](https://www.wesellmachines.com/)** covering **{data['source']['data_window']['start_quarter']}** "
        f"through **{data['source']['data_window']['end_quarter']}**. After applying currency/VAT normalization and "
        f"outlier filters (`€{m['price_filter_eur']['min']}–€{m['price_filter_eur']['max']:,}`), "
        f"**{s['priced_listings_included']:,}** priced listings inform the {q} benchmark.",
        "",
        "| Metric | Value | Notes |",
        "|---|---:|---|",
        f"| **Overall median asking price** | **{fmt_eur(ov['median_eur'])}** | IQR: {fmt_eur(ov['p25_eur'])} – {fmt_eur(ov['p75_eur'])} (`n={ov['n']:,}`) |",
        f"| Active listings median | {fmt_eur(act['median_eur'])} | IQR: {fmt_eur(act['p25_eur'])} – {fmt_eur(act['p75_eur'])} (`n={act['n']:,}`) |",
        f"| Archived SOLD listings median | {fmt_eur(sold['median_eur'])} | IQR: {fmt_eur(sold['p25_eur'])} – {fmt_eur(sold['p75_eur'])} (`n={sold['n']:,}`) |",
        f"| Published sectors / categories | {s['sectors_published']} / {s['categories_published']} | {s['categories_suppressed_low_n']} low-sample categories suppressed (`n < {m['min_sample_size_n']}`) |",
        f"| Manufacturing year coverage | {s['priced_with_yom_pct']}% | `n={s['priced_with_yom']}` ({s['year_from_column']} structured + {s['year_from_explicit_text']} explicit text) |",
        f"| Median days on market (excl. bulk sweep) | **{dom_clean['median_days']:.0f} days** | IQR: {dom_clean['p25_days']:.0f}–{dom_clean['p75_days']:.1f} d (`n={dom_clean['n']}`) |",
        f"| FX reference (ECB {m['fx_reference_date']}) | `1 EUR = {m['fx_rates']['EUR_PLN']} PLN` | `1 EUR = {m['fx_rates']['EUR_USD']} USD` |",
        "",
        "> **Geographic Transparency Notice:** The current sample is heavily anchored in **Poland "
        f"({data['countries'][0]['share_of_total_pct']}%)**. Treat these figures as Central & Eastern European dealer "
        "asking-price benchmarks denominated in EUR NET (ex-VAT), not a GDP-weighted EU-27 transaction index.",
        "",
        "---",
        "",
        "## 1. Price Benchmarks by Industrial Sector",
        "",
        "![European Used Machinery Prices by Sector](../charts/sector-median-prices.svg)",
        "",
        "| Sector | `n` (priced) | P25 (EUR) | Median (EUR) | P75 (EUR) | Share | Live WSM Inventory |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for sec in data["sectors"]:
        lines.append(
            f"| {sec['sector_name']} | {sec['n']} | {fmt_eur(sec['p25_eur'])} | **{fmt_eur(sec['median_eur'])}** | "
            f"{fmt_eur(sec['p75_eur'])} | {sec['share_of_priced_pct']:.1f}% | [Browse]({sec['wsm_url']}) |"
        )

    lines += [
        "",
        "---",
        "",
        "## 2. Top Machinery Categories",
        "",
        "![Top 15 Machinery Categories by Sample Size](../charts/top-categories-prices.svg)",
        "",
        "Showing the top 20 categories by priced sample size (all 48 published categories are available in [`data/index.csv`](../data/index.csv) and [`data/index.json`](../data/index.json)):",
        "",
        "| Category | Sector | `n` | P25 (EUR) | Median (EUR) | P75 (EUR) | Median YOM | WSM |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for cat in data["categories"][:20]:
        yom_str = str(cat["median_yom"]) if cat.get("median_yom") else "—"
        lines.append(
            f"| {cat['category_name']} | {cat['sector_name']} | {cat['n']} | {fmt_eur(cat['p25_eur'])} | "
            f"**{fmt_eur(cat['median_eur'])}** | {fmt_eur(cat['p75_eur'])} | {yom_str} | [Stock]({cat['wsm_url']}) |"
        )

    lines += [
        "",
        "---",
        "",
        "## 3. Depreciation by Machine Age",
        "",
        "![Relative Price Index by Machine Age](../charts/depreciation-curve.svg)",
        "",
        "- **Woodworking machinery** exhibits classic monotonic depreciation: machines aged 16–20 yrs trade at ~**50%** of 0–5 yr asking medians, and 30+ yr units near **22%**.",
        "- **Metalworking machinery** shows a **mix effect** in the 6–10 yr bucket (heavy CNC centers vs. lighter modern shop tools in the 0–5 yr bucket). Always compare like-for-like models and control systems when appraising assets.",
        "",
    ]
    for curve in data["depreciation_curves"]:
        if curve["scope"] == "sensitivity":
            continue
        lines += [
            f"### {curve['label']} (`n={curve['total_n']}`, base: `{curve['base_bucket']}` = 100)",
            "",
            "| Age Bucket | `n` | P25 (EUR) | Median (EUR) | P75 (EUR) | Index (0–5 yrs = 100) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for b in curve["buckets"]:
            lines.append(
                f"| {b['age_bucket']} | {b['n']} | {fmt_eur(b['p25_eur'])} | **{fmt_eur(b['median_eur'])}** | "
                f"{fmt_eur(b['p75_eur'])} | {b['index_base_100']:.1f} |"
            )
        lines.append("")

    lines += [
        "---",
        "",
        "## 4. Condition & OEM Brand Benchmarks",
        "",
        "![Median Asking Price by Reported Condition](../charts/condition-price-multiplier.svg)",
        "",
        "### Top OEM Brands (`n ≥ " + str(m["min_brand_sample_size_n"]) + "` priced listings)",
        "",
        "| Manufacturer | Primary Sector | `n` | P25 (EUR) | Median (EUR) | P75 (EUR) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for b in data["top_brands"]:
        lines.append(
            f"| {b['brand_name']} | {b['primary_sector']} | {b['n']} | {fmt_eur(b['p25_eur'])} | "
            f"**{fmt_eur(b['median_eur'])}** | {fmt_eur(b['p75_eur'])} |"
        )

    lines += [
        "",
        "---",
        "",
        "## 5. Geographic Distribution & Market Liquidity",
        "",
        "![Geographic Distribution of Sample](../charts/geographic-distribution.svg)",
        "",
        "![Quarterly Listing Supply and Archived Sales](../charts/quarterly-volume.svg)",
        "",
        f"- **Liquidity nuance:** Overall archived `SOLD` duration (`n={dom_all['n']}`) shows median **{dom_all['median_days']:.0f} days**, "
        f"heavily compressed by a **{liq['sweep_quarter_2025_q1_sold_count']}-unit catalog cleanup sweep in 2025-Q1**. "
        f"Excluding that quarter (`n={dom_clean['n']}` organic sold events), median time on market is **{dom_clean['median_days']:.0f} days** "
        f"(mean **{dom_clean['mean_days']:.1f} days**, IQR **{dom_clean['p25_days']:.0f}–{dom_clean['p75_days']:.1f} days**).",
        "",
        "---",
        "",
        "## 6. Methodology, Privacy & Limitations",
        "",
        f"- **Currency & Tax:** Converted to EUR NET (ex-VAT) using ECB reference rates dated **{m['fx_reference_date']}** "
        f"(`EUR/PLN = {m['fx_rates']['EUR_PLN']}`, `EUR/USD = {m['fx_rates']['EUR_USD']}`). "
        f"{s['gross_vat_normalized']} listings flagged as `GROSS` were normalized to NET using standard national VAT rates.",
        f"- **Privacy / k-Anonymity:** {m['anonymization']}",
        f"- **Year of Manufacture (YOM):** {m['yom_extraction']}",
        "",
        "### Known Limitations",
        "",
    ]
    for lim in m["known_limitations"]:
        lines.append(f"- {lim}")

    lines += [
        "",
        "---",
        "",
        "## Need an Asset-Specific Valuation or Pre-Purchase Inspection?",
        "",
        "- **Independent Machinery Appraisal:** [WeSellMachines.com Machine Appraisal](https://www.wesellmachines.com/machine-appraisal/)",
        "- **Pre-Purchase Checklists (Interactive PDF):** [`wesellmachines/used-machinery-inspection-checklists`](https://github.com/wesellmachines/used-machinery-inspection-checklists)",
        "- **OEM Directory (362 Manufacturers):** [`wesellmachines/industrial-machinery-manufacturers`](https://github.com/wesellmachines/industrial-machinery-manufacturers)",
        "- **33-Language Machinery Taxonomy (HS/CN/UNSPSC):** [`wesellmachines/used-machinery-taxonomy`](https://github.com/wesellmachines/used-machinery-taxonomy)",
        "- **Live Inventory MCP Server:** [`wesellmachines/wesellmachines-mcp`](https://github.com/wesellmachines/wesellmachines-mcp)",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build CSVs, quarterly archive, and Markdown report from data/index.json")
    parser.add_argument("--input", default="data/index.json")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--reports-dir", default="reports")
    parser.add_argument("--archive", action="store_true", help="Copy index.json into data/history/<quarter>.json")
    args = parser.parse_args()

    in_path = Path(args.input)
    data = json.loads(in_path.read_text(encoding="utf-8"))
    data_dir = Path(args.data_dir)
    reports_dir = Path(args.reports_dir)
    q = data["quarter"]

    write_csv(
        data_dir / "sectors.csv",
        [
            "sector_id", "sector_name", "sector_slug", "total_listings", "active_listings",
            "sold_listings", "n", "share_of_priced_pct", "p10_eur", "p25_eur",
            "median_eur", "p75_eur", "p90_eur", "mean_eur", "iqr_eur", "priced_with_yom", "wsm_url",
        ],
        data["sectors"],
    )

    write_csv(
        data_dir / "index.csv",
        [
            "category_id", "category_name", "sector_id", "sector_name", "total_listings",
            "active_priced_n", "sold_priced_n", "n", "p10_eur", "p25_eur", "median_eur",
            "p75_eur", "p90_eur", "mean_eur", "iqr_eur", "median_yom", "yom_sample_n", "wsm_url",
        ],
        data["categories"],
    )

    dep_rows = []
    for c in data["depreciation_curves"]:
        for b in c["buckets"]:
            dep_rows.append(
                {
                    "scope": c["scope"],
                    "label": c["label"],
                    "base_bucket": c["base_bucket"],
                    **b,
                }
            )
    write_csv(
        data_dir / "depreciation.csv",
        [
            "scope", "label", "base_bucket", "age_bucket", "age_min", "age_max",
            "n", "p10_eur", "p25_eur", "median_eur", "p75_eur", "p90_eur",
            "mean_eur", "iqr_eur", "index_base_100",
        ],
        dep_rows,
    )

    write_csv(
        data_dir / "countries.csv",
        [
            "country_iso", "country_name", "total_listings", "share_of_total_pct",
            "priced_n", "p25_eur", "median_eur", "p75_eur",
        ],
        data["countries"],
    )

    write_csv(
        data_dir / "quarterly_volume.csv",
        ["quarter", "listings_added", "listings_marked_sold", "note"],
        data["quarterly_volume"],
    )

    if args.archive:
        hist_path = data_dir / "history" / f"{q}.json"
        hist_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(in_path, hist_path)
        print(f"Archived snapshot to {hist_path}")

    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"{q}.md"
    report_path.write_text(build_report_md(data), encoding="utf-8")
    print(f"Generated CSVs in {data_dir}/ and report {report_path}")


if __name__ == "__main__":
    main()

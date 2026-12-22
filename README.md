# European Used Machinery Price Index

[![Validate Index](https://github.com/wesellmachines/european-used-machinery-price-index/actions/workflows/validate.yml/badge.svg)](https://github.com/wesellmachines/european-used-machinery-price-index/actions/workflows/validate.yml)
[![License: CC BY 4.0](https://img.shields.io/badge/License-CC%20BY%204.0-lightgrey.svg)](LICENSE)
[![Latest Snapshot](https://img.shields.io/badge/Snapshot-2026--Q4-0f4c81.svg)](reports/2026-Q4.md)

**Open, quarterly, k-anonymized price benchmarks, IQR ranges, age-depreciation curves, and market liquidity statistics for European used industrial machinery** — published by **[WeSellMachines.com](https://www.wesellmachines.com/)** (Spartacus Machinery Sp. z o.o., Poland) and authored by **[inż. Marcin Białczyk](https://www.wesellmachines.com/marcin-bialczyk/)**.

Built for industrial buyers, machinery dealers, equipment appraisers, leasing/finance analysts, journalists, and AI agents needing structured, reproducible **EUR NET (ex-VAT)** market data.

> **Latest Full Quarterly Report:** [`reports/2026-Q4.md`](reports/2026-Q4.md) · **Machine-readable Dataset:** [`data/index.json`](data/index.json) · **CSV Tables:** [`data/index.csv`](data/index.csv), [`data/sectors.csv`](data/sectors.csv), [`data/depreciation.csv`](data/depreciation.csv)

---

## Q4 2026 Snapshot Highlights

| KPI | Q4 2026 Value | Context |
|---|---:|---|
| **Public catalog sample** | **1,203** listings | 800 active + 403 archived sold (`2022-Q3` – `2026-Q4`) |
| **Priced listings included** | **1,151** | Normalized to EUR NET (ECB FX `2026-12-22`: `4.4338 PLN`, `1.0690 USD`) |
| **Overall median asking price** | **€11,200** | P25–P75 IQR: **€3,812 – €28,000** |
| **Active vs. archived SOLD median** | **€13,081** vs. **€7,420** | Reflects lower-ticket woodworking velocity & catalog mix |
| **Published benchmarks** | **15** sectors · **48** categories | **135** low-sample categories suppressed (`n < 5`) |
| **Organic time on market** | **90 days** median | Excl. `2025-Q1` catalog sweep (`n=51`, IQR 30–366.5 d) |

> **Transparency Note (Geographic Skew):** 98.0% of listings in the v1.0 sample originate from **Poland** (Central & Eastern Europe). Interpret headline figures as **CEE/European dealer asking-price benchmarks** rather than a GDP-weighted EU-27 transaction index. Full disclosure and limitations are documented in [`reports/2026-Q4.md`](reports/2026-Q4.md#6-methodology-privacy--limitations).

---

## Visual Overview (SVG Charts)

### Price Ranges by Industrial Sector (EUR NET, log scale)
![European Used Machinery Prices by Sector](charts/sector-median-prices.svg)

### Relative Price Index by Machine Age
![Relative Price Index by Machine Age](charts/depreciation-curve.svg)

### Top 15 Machinery Categories
![Top 15 Machinery Categories by Sample Size](charts/top-categories-prices.svg)

### Quarterly Listing Supply & Geographic Disclosure
![Quarterly Listing Supply and Archived Sales](charts/quarterly-volume.svg)

![Geographic Distribution of Sample](charts/geographic-distribution.svg)

---

## Repository Structure

| Path | Description |
|---|---|
| `data/index.json` | Canonical k-anonymized quarterly price index (JSON Schema validated) |
| `data/index.csv` | Category-level benchmarks (`n ≥ 5`, EUR NET P10/P25/Median/P75/P90/Mean/IQR) |
| `data/sectors.csv` | Sector-level summary table |
| `data/depreciation.csv` | Age-bucket depreciation curves (overall, column-only sensitivity, top sectors) |
| `data/countries.csv` | Geographic sample distribution (small cells grouped/suppressed) |
| `data/quarterly_volume.csv` | Quarterly supply inflow & archived sold timeline |
| `data/history/2026-Q4.json` | Immutable archived quarterly snapshot for longitudinal tracking |
| `charts/*.svg` | Pure-Python generated vector SVG charts (zero raster blobs) |
| `reports/2026-Q4.md` | Full quarterly narrative benchmark report & methodology |
| `schema/index.schema.json` | JSON Schema (Draft 2020-12) |
| `scripts/aggregate_wsm_index.py` | Read-only MySQL aggregation script (enforces strict k-anonymity `min_n`) |
| `scripts/generate_charts.py` | Pure-stdlib SVG chart generator (runs from `data/index.json`, no DB needed) |
| `scripts/build_report.py` | Regenerates all CSVs, quarterly archive, and Markdown report |

---

## Quick Start

### Python (Zero Dependencies)

```python
import json
from urllib.request import urlopen

url = "https://raw.githubusercontent.com/wesellmachines/european-used-machinery-price-index/main/data/index.json"
idx = json.load(urlopen(url))

print(f"Quarter: {idx['quarter']} | Overall median: €{idx['summary']['overall_price_stats']['median_eur']:,}")
for s in idx["sectors"][:5]:
    print(f"  {s['sector_name']}: €{s['median_eur']:,} (IQR €{s['p25_eur']:,}–€{s['p75_eur']:,}, n={s['n']})")
```

### `jq`

```bash
# List categories with median >= €20,000
jq -r '.categories[] | select(.median_eur >= 20000) | "\(.category_name): €\(.median_eur) (n=\(.n))"' data/index.json
```

### Local Regeneration & Validation

```bash
pip install -r requirements-dev.txt
python3 scripts/generate_charts.py --input data/index.json --out-dir charts
python3 scripts/build_report.py --input data/index.json --data-dir data --reports-dir reports
pytest -v
```

---

## Privacy, Methodology & Anonymization

- **Strict k-anonymity:** No listing IDs, titles, seller names, emails, phones, cities, serial numbers, or individual listing prices are ever exported. Price quantiles are suppressed whenever `n < 5` (`n < 8` for OEM brand medians).
- **FX & Tax Normalization:** Normalized to **EUR NET (ex-VAT)** using official European Central Bank (ECB) reference rates (`eurofxref-daily`). Listings flagged `GROSS` are adjusted using standard national VAT rates.
- **Reproducible CI:** Every push and PR validates `data/index.json` against `schema/index.schema.json`, checks for zero PII leakage, verifies quantile monotonicity, and confirms generated CSVs, SVGs, and reports stay in sync.
- **Quarterly Release Cadence:** Scheduled workflow (`.github/workflows/quarterly-snapshot.yml`) opens a quarterly refresh reminder at the start of each calendar quarter (`Jan / Apr / Jul / Oct`) for publishing the next read-only snapshot.

---

## WeSellMachines Open-Source Ecosystem

Explore all 5 open-source repositories maintained by **[WeSellMachines.com](https://www.wesellmachines.com/)** (plus multi-protocol agent specs):

| Repository | Purpose |
|---|---|
| [`wesellmachines/wesellmachines-mcp`](https://github.com/wesellmachines/wesellmachines-mcp) | Installable MCP server & CLI for querying live inventory & submitting RFQs |
| [`wesellmachines/used-machinery-taxonomy`](https://github.com/wesellmachines/used-machinery-taxonomy) | 33-language taxonomy of 318 machinery categories mapped to HS 2022, EU CN 2026 & UNSPSC v26 |
| [`wesellmachines/industrial-machinery-manufacturers`](https://github.com/wesellmachines/industrial-machinery-manufacturers) | Open directory of 362 global OEMs across 16 sectors with verified WSM links |
| [`wesellmachines/used-machinery-inspection-checklists`](https://github.com/wesellmachines/used-machinery-inspection-checklists) | Engineering pre-purchase inspection checklists & interactive PDF web app ([GitHub Pages](https://wesellmachines.github.io/used-machinery-inspection-checklists/)) |
| **`wesellmachines/european-used-machinery-price-index`** | **This repository** — quarterly anonymized pricing, depreciation & liquidity benchmarks |
| [`Spartacus-Machinery/a2machine-agent`](https://github.com/Spartacus-Machinery/a2machine-agent) | Multi-protocol agent manifests (**A2A v1.0**, **MCP Streamable HTTP**, **OpenAPI 3.1**, **Poppy 1.0**) |

- **Live Marketplace:** [WeSellMachines.com](https://www.wesellmachines.com/) · [Categories](https://www.wesellmachines.com/categories/) · [Brands](https://www.wesellmachines.com/brands/) · [Independent Machine Appraisal](https://www.wesellmachines.com/machine-appraisal/)

---

## Citation & License

Released under **[Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE)**. You may share, visualize, and adapt this benchmark commercially or academically with attribution to **WeSellMachines.com / inż. Marcin Białczyk**. See [`CITATION.cff`](CITATION.cff).

```bibtex
@dataset{bialczyk2026europeanusedmachinerypriceindex,
  author       = {Bia{\l}czyk, Marcin and {WeSellMachines.com}},
  title        = {European Used Machinery Price Index (2026-Q4)},
  year         = {2026},
  version      = {2026.4.0},
  publisher    = {WeSellMachines.com (Spartacus Machinery Sp. z o.o.)},
  url          = {https://github.com/wesellmachines/european-used-machinery-price-index},
  license      = {CC-BY-4.0}
}
```

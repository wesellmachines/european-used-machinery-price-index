#!/usr/bin/env python3
"""Read-only aggregator producing the anonymized European Used Machinery Price Index.

Connects read-only to the WeSellMachines.com MySQL database (or accepts a DB name
via --db) and emits ONLY aggregated, k-anonymized statistics (never individual
listing IDs, titles, seller details, contact info, cities, serials, or raw prices).

Usage:
    python3 scripts/aggregate_wsm_index.py \
        --db wesell \
        --quarter 2026-Q4 \
        --fx-date 2026-12-22 --eur-pln 4.4338 --eur-usd 1.0690 \
        --output data/index.json \
        --min-n 5
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import math
import re
import statistics
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# Standard VAT rates used solely to normalize the tiny minority of GROSS listings to NET.
VAT_RATE_BY_COUNTRY_ISO = {
    "PL": 0.23,
    "DE": 0.19,
    "IT": 0.22,
    "CZ": 0.21,
    "GB": 0.20,
    "RS": 0.20,
}

# Location ID -> ISO-2 / English label mapping (resolved from ogloszenia_locations)
COUNTRY_NAME_TO_ISO = {
    "polska": ("PL", "Poland"),
    "poland": ("PL", "Poland"),
    "niemcy": ("DE", "Germany"),
    "germany": ("DE", "Germany"),
    "united kingdom": ("GB", "United Kingdom"),
    "wielka brytania": ("GB", "United Kingdom"),
    "włochy": ("IT", "Italy"),
    "wlochy": ("IT", "Italy"),
    "italy": ("IT", "Italy"),
    "czechy": ("CZ", "Czechia"),
    "czechia": ("CZ", "Czechia"),
    "serbia": ("RS", "Serbia"),
}

# High-confidence explicit manufacturing year patterns (checked in priority order).
# Intentionally avoids bare 4-digit numbers that frequently match model names/dimensions.
EXPLICIT_YEAR_PATTERNS = [
    re.compile(
        r"(?:rok\s+produkcji|rok\s+prod\.?|rocznik|r\.?\s*prod\.?|r\.?\s*p\.?|"
        r"year\s+of\s+(?:manufacture|production|build|construction)|"
        r"manufactured(?:\s+in)?|built(?:\s+in)?|mfg\.?\s*year|yom|"
        r"baujahr|bj\.?|année\s+de\s+construction|anno\s+di\s+costruzione|"
        r"año\s+de\s+fabricación|jaar\s+van\s+fabricage|"
        r"rok|year)"
        r"[\s:.\-/]*((?:19[6-9]\d|20[0-2]\d))(?![\d])",
        re.IGNORECASE,
    ),
    re.compile(r"\b((?:19[7-9]\d|20[0-2]\d))\s*r\.?(?=\s|,|;|\)|$)", re.IGNORECASE),
]

AGE_BUCKETS = [
    ("0-5 yrs", 0, 5),
    ("6-10 yrs", 6, 10),
    ("11-15 yrs", 11, 15),
    ("16-20 yrs", 16, 20),
    ("21-30 yrs", 21, 30),
    ("30+ yrs", 31, 120),
]

MIN_REASONABLE_PRICE_EUR = 100.0
MAX_REASONABLE_PRICE_EUR = 2_000_000.0
CURRENT_REF_YEAR = 2026


def mysql_query_json_rows(db: str, sql: str) -> list[list[str]]:
    """Run a read-only SELECT query and return decoded TSV rows."""
    cmd = [
        "mysql",
        "--default-character-set=utf8mb4",
        "-N",
        "-B",
        db,
        "-e",
        sql,
    ]
    raw = subprocess.check_output(cmd).decode("utf-8", errors="replace")
    rows: list[list[str]] = []
    for line in raw.splitlines():
        rows.append(line.split("\t"))
    return rows


def unescape_mysql_field(val: str) -> str:
    if val == "NULL" or val == "\\N":
        return ""
    return val.replace("\\n", " ").replace("\\r", " ").replace("\\t", " ").replace("\\\\", "\\")


def decode_b64_field(val: str) -> str:
    if not val or val == "NULL" or val == "\\N":
        return ""
    try:
        return base64.b64decode(val.replace("\\n", "")).decode("utf-8", errors="replace")
    except Exception:
        return ""


def percentile(sorted_vals: list[float], p: float) -> float:
    """Linear interpolation percentile (same as numpy's default 'linear')."""
    if not sorted_vals:
        raise ValueError("Cannot compute percentile of empty list")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def price_stats(vals: list[float]) -> dict[str, Any]:
    s = sorted(vals)
    n = len(s)
    med = statistics.median(s)
    p10 = percentile(s, 10)
    p25 = percentile(s, 25)
    p75 = percentile(s, 75)
    p90 = percentile(s, 90)
    mean = statistics.fmean(s)
    # Round to nearest whole EUR for readability and extra anonymity
    r_p25 = round(p25)
    r_p75 = round(p75)
    return {
        "n": n,
        "p10_eur": round(p10),
        "p25_eur": r_p25,
        "median_eur": round(med),
        "p75_eur": r_p75,
        "p90_eur": round(p90),
        "mean_eur": round(mean),
        "iqr_eur": r_p75 - r_p25,
    }


def extract_explicit_year(title: str, additional: str, text: str, max_year: int) -> int | None:
    blob = f"{title} | {additional} | {text}"
    for pat in EXPLICIT_YEAR_PATTERNS:
        m = pat.search(blob)
        if m:
            y = int(m.group(1))
            if 1955 <= y <= max_year:
                return y
    return None


def bucket_for_age(age: int) -> str | None:
    for label, lo, hi in AGE_BUCKETS:
        if lo <= age <= hi:
            return label
    return None


def fetch_country_lookup(db: str) -> dict[int, tuple[str, str]]:
    sql = "SELECT id, name FROM ogloszenia_locations WHERE type = 'country';"
    mapping: dict[int, tuple[str, str]] = {}
    for r in mysql_query_json_rows(db, sql):
        if len(r) < 2 or not r[0].isdigit():
            continue
        cid = int(r[0])
        raw_name = unescape_mysql_field(r[1]).strip().lower()
        mapping[cid] = COUNTRY_NAME_TO_ISO.get(raw_name, ("OTHER", "Other / Unmapped"))
    return mapping


def normalize_price_eur(
    cost: float,
    currency: str,
    cost_tax: str,
    country_iso: str,
    eur_pln: float,
    eur_usd: float,
) -> tuple[float | None, bool]:
    cur = currency.strip().upper()
    if cur == "EUR":
        val = cost
    elif cur == "PLN":
        val = cost / eur_pln
    elif cur == "USD":
        val = cost / eur_usd
    else:
        return None, False

    was_gross_normalized = False
    if cost_tax.strip().upper() == "GROSS":
        vat = VAT_RATE_BY_COUNTRY_ISO.get(country_iso, 0.23)
        val = val / (1.0 + vat)
        was_gross_normalized = True

    if not (MIN_REASONABLE_PRICE_EUR <= val <= MAX_REASONABLE_PRICE_EUR):
        return None, was_gross_normalized
    return val, was_gross_normalized


def fetch_records(
    db: str,
    eur_pln: float,
    eur_usd: float,
    ref_year: int,
    country_map: dict[int, tuple[str, str]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    sql = """
    SELECT
        a.status,
        COALESCE(a.cost, 0),
        COALESCE(UPPER(TRIM(a.cost_currency)), ''),
        COALESCE(a.cost_tax, 'NET'),
        COALESCE(a.cost_hide, 'FALSE'),
        COALESCE(a.for_free, 'FALSE'),
        COALESCE(a.country, 0),
        COALESCE(a.year, 0),
        COALESCE(NULLIF(TRIM(a.machine_condition), ''), 'unknown'),
        TO_BASE64(COALESCE(NULLIF(TRIM(a.brand), ''), '')),
        c.id,
        TO_BASE64(c.name),
        TO_BASE64(c.name_rw),
        c.children,
        COALESCE(p.id, c.id),
        TO_BASE64(COALESCE(p.name, c.name)),
        TO_BASE64(COALESCE(p.name_rw, c.name_rw)),
        YEAR(a.create_date),
        QUARTER(a.create_date),
        CASE WHEN a.status = 'SOLD' AND a.sold_at IS NOT NULL AND a.sold_at > a.create_date
             THEN DATEDIFF(a.sold_at, a.create_date) ELSE '' END,
        CASE WHEN a.status = 'SOLD' AND a.sold_at IS NOT NULL
             THEN CONCAT(YEAR(a.sold_at), '-Q', QUARTER(a.sold_at)) ELSE '' END,
        TO_BASE64(LEFT(COALESCE(a.title, ''), 300)),
        TO_BASE64(LEFT(COALESCE(a.additional, ''), 1000)),
        TO_BASE64(LEFT(COALESCE(a.text, ''), 3000))
    FROM ogloszenia_announcement a
    JOIN ogloszenia_announcement_category_en c ON c.id = a.category
    LEFT JOIN ogloszenia_announcement_category_en p ON p.id = c.children
    WHERE a.status IN ('ACCEPT', 'SOLD')
      AND a.display = 'TRUE';
    """
    expected_rows = int(
        mysql_query_json_rows(
            db,
            "SELECT COUNT(*) FROM ogloszenia_announcement a "
            "JOIN ogloszenia_announcement_category_en c ON c.id = a.category "
            "WHERE a.status IN ('ACCEPT','SOLD') AND a.display='TRUE';",
        )[0][0]
    )
    raw_rows = mysql_query_json_rows(db, sql)
    if len(raw_rows) != expected_rows:
        raise RuntimeError(f"Row count mismatch: expected {expected_rows}, got {len(raw_rows)}")
    records: list[dict[str, Any]] = []
    stats_counters = {
        "total_public_listings": 0,
        "active_listings": 0,
        "sold_listings": 0,
        "excluded_hidden_or_free_or_zero": 0,
        "excluded_unsupported_currency_or_outlier": 0,
        "gross_vat_normalized": 0,
        "year_from_column": 0,
        "year_from_explicit_text": 0,
        "year_missing": 0,
    }

    for r in raw_rows:
        if len(r) < 24:
            raise RuntimeError(f"Malformed TSV row with {len(r)} columns (expected 24)")
        status = r[0].strip()
        try:
            cost = float(r[1])
        except ValueError:
            cost = 0.0
        currency = r[2]
        cost_tax = r[3]
        cost_hide = r[4].strip()
        for_free = r[5].strip()
        country_id = int(r[6]) if r[6].isdigit() else 0
        year_col = int(r[7]) if r[7].isdigit() else 0
        condition = r[8].strip().lower()
        brand = decode_b64_field(r[9]).strip()
        cat_id = int(r[10]) if r[10].isdigit() else 0
        cat_name = decode_b64_field(r[11]).strip()
        cat_slug = decode_b64_field(r[12]).strip()
        cat_parent_id = int(r[13]) if r[13].isdigit() else 0
        sector_id = int(r[14]) if r[14].isdigit() else cat_id
        sector_name = decode_b64_field(r[15]).strip()
        sector_slug = decode_b64_field(r[16]).strip()
        create_yr = int(r[17]) if r[17].isdigit() else 0
        create_q = int(r[18]) if r[18].isdigit() else 0
        days_on_market = int(r[19]) if r[19].isdigit() else None
        sold_quarter = r[20].strip()
        title = decode_b64_field(r[21])
        additional = decode_b64_field(r[22])
        text = decode_b64_field(r[23])

        iso, country_name = country_map.get(country_id, ("OTHER", "Other / Unmapped"))

        stats_counters["total_public_listings"] += 1
        if status == "ACCEPT":
            stats_counters["active_listings"] += 1
        else:
            stats_counters["sold_listings"] += 1

        price_eur: float | None = None
        if cost > 0 and cost_hide != "TRUE" and for_free != "TRUE":
            price_eur, was_gross = normalize_price_eur(
                cost, currency, cost_tax, iso, eur_pln, eur_usd
            )
            if was_gross and price_eur is not None:
                stats_counters["gross_vat_normalized"] += 1
            if price_eur is None:
                stats_counters["excluded_unsupported_currency_or_outlier"] += 1
        else:
            stats_counters["excluded_hidden_or_free_or_zero"] += 1

        yom: int | None = None
        yom_source: str | None = None
        if 1955 <= year_col <= ref_year + 1:
            yom = year_col
            yom_source = "column"
            stats_counters["year_from_column"] += 1
        else:
            ext = extract_explicit_year(title, additional, text, ref_year + 1)
            if ext is not None:
                yom = ext
                yom_source = "text_explicit"
                stats_counters["year_from_explicit_text"] += 1
            else:
                stats_counters["year_missing"] += 1

        # Build canonical WSM category URL (verified pattern: /sector/category/ or /sector/)
        if cat_parent_id > 0 and sector_slug and cat_slug:
            wsm_url = f"https://www.wesellmachines.com/{sector_slug}/{cat_slug}/"
        elif sector_slug:
            wsm_url = f"https://www.wesellmachines.com/{sector_slug}/"
        else:
            wsm_url = "https://www.wesellmachines.com/"

        # Compute age relative to listing year for sold items or reference year for active
        if yom is not None:
            age_ref = create_yr if (status == "SOLD" and 2022 <= create_yr <= ref_year) else ref_year
            age = max(0, age_ref - yom)
        else:
            age = None

        records.append(
            {
                "status": status,
                "price_eur": price_eur,
                "currency_orig": currency,
                "country_iso": iso,
                "country_name": country_name,
                "yom": yom,
                "yom_source": yom_source,
                "age": age,
                "age_bucket": bucket_for_age(age) if age is not None else None,
                "condition": condition,
                "brand_norm": brand.lower() if brand else "",
                "brand_display": brand,
                "cat_id": cat_id,
                "cat_name": cat_name,
                "cat_slug": cat_slug,
                "sector_id": sector_id,
                "sector_name": sector_name,
                "sector_slug": sector_slug,
                "wsm_url": wsm_url,
                "create_quarter": f"{create_yr}-Q{create_q}" if create_yr and create_q else "",
                "sold_quarter": sold_quarter,
                "days_on_market": days_on_market,
            }
        )

    return records, stats_counters


def build_index_payload(
    records: list[dict[str, Any]],
    counters: dict[str, int],
    quarter: str,
    fx_date: str,
    eur_pln: float,
    eur_usd: float,
    min_n: int,
    ref_year: int,
) -> dict[str, Any]:
    priced = [r for r in records if r["price_eur"] is not None]
    active_priced = [r for r in priced if r["status"] == "ACCEPT"]
    sold_priced = [r for r in priced if r["status"] == "SOLD"]

    # Currency shares (priced only)
    curr_counts = Counter(r["currency_orig"] for r in priced if r["currency_orig"])
    currency_mix = [
        {
            "currency": cur,
            "n": cnt,
            "share_pct": round(100.0 * cnt / len(priced), 1),
        }
        for cur, cnt in curr_counts.most_common()
    ]

    # Overall market KPIs
    overall_stats = price_stats([r["price_eur"] for r in priced])
    active_stats = price_stats([r["price_eur"] for r in active_priced]) if len(active_priced) >= min_n else None
    sold_stats = price_stats([r["price_eur"] for r in sold_priced]) if len(sold_priced) >= min_n else None

    # Market liquidity (sold days on market) — separate overall vs excluding 2025-Q1 bulk sweep
    sold_dom_all = sorted(r["days_on_market"] for r in records if r["status"] == "SOLD" and r["days_on_market"] is not None)
    sold_dom_excl_sweep = sorted(
        r["days_on_market"]
        for r in records
        if r["status"] == "SOLD" and r["days_on_market"] is not None and r["sold_quarter"] != "2025-Q1"
    )
    sweep_count = sum(1 for r in records if r["status"] == "SOLD" and r["sold_quarter"] == "2025-Q1")

    def dom_summary(vals: list[int]) -> dict[str, Any] | None:
        if len(vals) < min_n:
            return None
        return {
            "n": len(vals),
            "p25_days": round(percentile([float(v) for v in vals], 25), 1),
            "median_days": round(statistics.median(vals), 1),
            "p75_days": round(percentile([float(v) for v in vals], 75), 1),
            "mean_days": round(statistics.fmean(vals), 1),
        }

    # Sectors (apply min_n strictly for price stats)
    sec_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    sec_meta: dict[int, dict[str, Any]] = {}
    for r in records:
        sid = r["sector_id"]
        sec_groups[sid].append(r)
        sec_meta[sid] = {
            "sector_id": sid,
            "sector_name": r["sector_name"],
            "sector_slug": r["sector_slug"],
            "wsm_url": f"https://www.wesellmachines.com/{r['sector_slug']}/" if r["sector_slug"] else "https://www.wesellmachines.com/",
        }

    sectors_out: list[dict[str, Any]] = []
    for sid, rows in sec_groups.items():
        p_vals = [x["price_eur"] for x in rows if x["price_eur"] is not None]
        if len(p_vals) < min_n:
            continue
        active_n = sum(1 for x in rows if x["status"] == "ACCEPT")
        sold_n = sum(1 for x in rows if x["status"] == "SOLD")
        with_yom_n = sum(1 for x in rows if x["price_eur"] is not None and x["yom"] is not None)
        st = price_stats(p_vals)
        sectors_out.append(
            {
                **sec_meta[sid],
                "total_listings": len(rows),
                "active_listings": active_n,
                "sold_listings": sold_n,
                "priced_with_yom": with_yom_n,
                "share_of_priced_pct": round(100.0 * len(p_vals) / len(priced), 1),
                **st,
            }
        )
    sectors_out.sort(key=lambda x: (-x["n"], -x["median_eur"]))

    # Categories (strict min_n)
    cat_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    cat_meta: dict[int, dict[str, Any]] = {}
    for r in records:
        cid = r["cat_id"]
        cat_groups[cid].append(r)
        cat_meta[cid] = {
            "category_id": cid,
            "category_name": r["cat_name"],
            "sector_id": r["sector_id"],
            "sector_name": r["sector_name"],
            "wsm_url": r["wsm_url"],
        }

    categories_out: list[dict[str, Any]] = []
    suppressed_categories = 0
    for cid, rows in cat_groups.items():
        p_vals = [x["price_eur"] for x in rows if x["price_eur"] is not None]
        if len(p_vals) < min_n:
            suppressed_categories += 1
            continue
        active_vals = [x["price_eur"] for x in rows if x["price_eur"] is not None and x["status"] == "ACCEPT"]
        sold_vals = [x["price_eur"] for x in rows if x["price_eur"] is not None and x["status"] == "SOLD"]
        yoms = [x["yom"] for x in rows if x["price_eur"] is not None and x["yom"] is not None]
        st = price_stats(p_vals)
        categories_out.append(
            {
                **cat_meta[cid],
                "total_listings": len(rows),
                "active_priced_n": len(active_vals),
                "sold_priced_n": len(sold_vals),
                "median_yom": round(statistics.median(yoms)) if len(yoms) >= min_n else None,
                "yom_sample_n": len(yoms),
                **st,
            }
        )
    categories_out.sort(key=lambda x: (-x["n"], -x["median_eur"]))

    # Depreciation curves (overall + sectors with >= 3 populated buckets of n >= min_n)
    def build_age_curve(subset: list[dict[str, Any]], label: str, scope: str) -> dict[str, Any] | None:
        by_bucket: dict[str, list[float]] = defaultdict(list)
        for x in subset:
            if x["price_eur"] is not None and x["age_bucket"] is not None:
                by_bucket[x["age_bucket"]].append(x["price_eur"])
        buckets = []
        for b_label, lo, hi in AGE_BUCKETS:
            vals = by_bucket.get(b_label, [])
            if len(vals) < min_n:
                continue
            st = price_stats(vals)
            buckets.append(
                {
                    "age_bucket": b_label,
                    "age_min": lo,
                    "age_max": hi,
                    **st,
                }
            )
        if len(buckets) < 2:
            return None
        # Normalize index to the youngest populated bucket = 100.0
        base_med = buckets[0]["median_eur"]
        base_label = buckets[0]["age_bucket"]
        for b in buckets:
            b["index_base_100"] = round(100.0 * b["median_eur"] / base_med, 1) if base_med > 0 else None
        return {
            "scope": scope,
            "label": label,
            "base_bucket": base_label,
            "total_n": sum(b["n"] for b in buckets),
            "buckets": buckets,
        }

    depreciation_curves: list[dict[str, Any]] = []
    overall_curve = build_age_curve(priced, "All Industrial Machinery", "overall")
    if overall_curve:
        depreciation_curves.append(overall_curve)
    # Also compute structured-column-only overall curve for sensitivity comparison
    col_only_priced = [r for r in priced if r["yom_source"] == "column"]
    col_curve = build_age_curve(col_only_priced, "All Machinery (Structured Year Column Only)", "sensitivity")
    if col_curve:
        depreciation_curves.append(col_curve)
    # Sector-level depreciation curves (top sectors with sufficient dated samples)
    for sec in sectors_out[:6]:
        sec_rows = sec_groups[sec["sector_id"]]
        c = build_age_curve(sec_rows, sec["sector_name"], "sector")
        if c and len(c["buckets"]) >= 3:
            depreciation_curves.append(c)

    # Machine condition multipliers (relative to 'operational' = 1.00)
    cond_groups: dict[str, list[float]] = defaultdict(list)
    for r in priced:
        cond_groups[r["condition"]].append(r["price_eur"])
    op_med = statistics.median(cond_groups["operational"]) if len(cond_groups["operational"]) >= min_n else overall_stats["median_eur"]
    conditions_out = []
    for cond in ["new", "refurbished", "operational", "needs_repair", "for_parts", "unknown"]:
        vals = cond_groups.get(cond, [])
        if len(vals) < min_n:
            continue
        st = price_stats(vals)
        conditions_out.append(
            {
                "condition": cond,
                "ratio_vs_operational": round(st["median_eur"] / op_med, 2) if op_med > 0 else None,
                **st,
            }
        )

    # Geographic distribution (always report counts/shares for transparency; suppress prices where n < min_n)
    geo_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        geo_groups[(r["country_iso"], r["country_name"])].append(r)

    countries_out = []
    other_small_listings = 0
    for (iso, cname), rows in sorted(geo_groups.items(), key=lambda kv: -len(kv[1])):
        p_vals = [x["price_eur"] for x in rows if x["price_eur"] is not None]
        if iso == "OTHER" or len(rows) < 2:
            other_small_listings += len(rows)
            continue
        entry: dict[str, Any] = {
            "country_iso": iso,
            "country_name": cname,
            "total_listings": len(rows),
            "share_of_total_pct": round(100.0 * len(rows) / len(records), 2),
            "priced_n": len(p_vals),
            "median_eur": round(statistics.median(p_vals)) if len(p_vals) >= min_n else None,
            "p25_eur": round(percentile(sorted(p_vals), 25)) if len(p_vals) >= min_n else None,
            "p75_eur": round(percentile(sorted(p_vals), 75)) if len(p_vals) >= min_n else None,
        }
        countries_out.append(entry)
    if other_small_listings > 0:
        countries_out.append(
            {
                "country_iso": "OTHER",
                "country_name": "Other / Single-Listing Countries (Grouped)",
                "total_listings": other_small_listings,
                "share_of_total_pct": round(100.0 * other_small_listings / len(records), 2),
                "priced_n": None,
                "median_eur": None,
                "p25_eur": None,
                "p75_eur": None,
            }
        )

    # Top OEM brand-level medians (only brands with n >= 8 priced listings — aggregate benchmark only)
    brand_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    brand_display: dict[str, str] = {}
    junk_brands = {"", "other", "unknown", "none", "inna", "nieznana", "brak", "n/a"}
    for r in priced:
        bn = r["brand_norm"]
        if bn in junk_brands or len(bn) < 2:
            continue
        brand_groups[bn].append(r)
        brand_display.setdefault(bn, r["brand_display"])

    brand_min_n = max(min_n, 8)
    brands_out = []
    for bn, rows in brand_groups.items():
        if len(rows) < brand_min_n:
            continue
        vals = [x["price_eur"] for x in rows]
        sec_counts = Counter(x["sector_name"] for x in rows)
        top_sector = sec_counts.most_common(1)[0][0]
        st = price_stats(vals)
        brands_out.append(
            {
                "brand_name": brand_display[bn],
                "primary_sector": top_sector,
                **st,
            }
        )
    brands_out.sort(key=lambda x: (-x["n"], -x["median_eur"]))

    # Quarterly volume time series (created vs marked sold)
    created_by_q = Counter(r["create_quarter"] for r in records if r["create_quarter"])
    sold_by_q = Counter(r["sold_quarter"] for r in records if r["sold_quarter"])
    all_quarters = sorted(set(created_by_q.keys()) | set(sold_by_q.keys()))
    quarterly_volume = [
        {
            "quarter": q,
            "listings_added": created_by_q.get(q, 0),
            "listings_marked_sold": sold_by_q.get(q, 0),
            "note": "Catalog status sweep (bulk archive)" if q == "2025-Q1" else "",
        }
        for q in all_quarters
    ]

    return {
        "schema_version": "1.0.0",
        "index_name": "European Used Machinery Price Index",
        "quarter": quarter,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "publisher": "WeSellMachines.com (Spartacus Machinery Sp. z o.o.)",
            "publisher_url": "https://www.wesellmachines.com/",
            "author": "inż. Marcin Białczyk",
            "license": "CC-BY-4.0",
            "snapshot_scope": "Aggregated, anonymized active (ACCEPT) and archived sold (SOLD) industrial machinery listings displayed publicly on WeSellMachines.com",
            "data_window": {
                "start_quarter": all_quarters[0] if all_quarters else "",
                "end_quarter": all_quarters[-1] if all_quarters else "",
            },
        },
        "methodology": {
            "base_currency": "EUR",
            "tax_basis": "NET (ex-VAT)",
            "fx_reference_source": "European Central Bank (ECB) eurofxref-daily",
            "fx_reference_date": fx_date,
            "fx_rates": {
                "EUR_PLN": eur_pln,
                "EUR_USD": eur_usd,
            },
            "min_sample_size_n": min_n,
            "min_brand_sample_size_n": brand_min_n,
            "price_filter_eur": {
                "min": int(MIN_REASONABLE_PRICE_EUR),
                "max": int(MAX_REASONABLE_PRICE_EUR),
            },
            "reference_year_for_age": ref_year,
            "yom_extraction": "Structured DB year column first; fallback to explicit multilingual regex patterns (e.g. 'rok produkcji', 'Baujahr', 'YOM', 'year of manufacture') on title/description. Bare 4-digit numbers are excluded to avoid model-number false positives.",
            "anonymization": f"Strictly k-anonymized aggregate output. Zero listing IDs, seller identities, contact details, cities, serial numbers, or exact single-listing prices are exported. Price quantiles are suppressed whenever n < {min_n}.",
            "known_limitations": [
                "Geographic skew: the sample is heavily anchored in Poland (Central & Eastern Europe). Interpret headline EUR medians primarily as CEE/European dealer asking-price benchmarks rather than a GDP-weighted EU-27 index.",
                "Asking vs. transacted prices: prices reflect listed NET asking prices (including final listed price of archived SOLD items), not negotiated invoice close prices.",
                "Bulk status sweep: 2025-Q1 contains a catalog cleanup sweep marking older listings SOLD; therefore market liquidity metrics are reported both overall and excluding 2025-Q1.",
                "Manufacturing year coverage: structured year metadata is incomplete on older imported listings, so explicit text extraction supplements column coverage; both combined and column-only sensitivity curves are published.",
                "Specification heterogeneity: categories span varying capacities, sizes, and tooling packages (e.g. small vs. heavy CNC machines), producing wide IQRs. Always evaluate P25-P75 alongside machine condition and inspection status.",
            ],
        },
        "summary": {
            **counters,
            "priced_listings_included": len(priced),
            "priced_with_yom": sum(1 for r in priced if r["yom"] is not None),
            "priced_with_yom_pct": round(100.0 * sum(1 for r in priced if r["yom"] is not None) / len(priced), 1),
            "categories_published": len(categories_out),
            "categories_suppressed_low_n": suppressed_categories,
            "sectors_published": len(sectors_out),
            "brands_published": len(brands_out),
            "overall_price_stats": overall_stats,
            "active_price_stats": active_stats,
            "sold_price_stats": sold_stats,
            "currency_mix": currency_mix,
            "market_liquidity": {
                "sold_with_duration_all": dom_summary(sold_dom_all),
                "sold_with_duration_excl_2025_q1_sweep": dom_summary(sold_dom_excl_sweep),
                "sweep_quarter_2025_q1_sold_count": sweep_count,
            },
        },
        "sectors": sectors_out,
        "categories": categories_out,
        "depreciation_curves": depreciation_curves,
        "conditions": conditions_out,
        "countries": countries_out,
        "top_brands": brands_out,
        "quarterly_volume": quarterly_volume,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Aggregate anonymized WSM price index from MySQL (read-only).")
    parser.add_argument("--db", default="wesell", help="MySQL database name")
    parser.add_argument("--quarter", required=True, help="Report quarter label, e.g. 2026-Q4")
    parser.add_argument("--fx-date", required=True, help="ECB FX reference date, e.g. 2026-12-22")
    parser.add_argument("--eur-pln", type=float, required=True, help="PLN per 1 EUR")
    parser.add_argument("--eur-usd", type=float, required=True, help="USD per 1 EUR")
    parser.add_argument("--min-n", type=int, default=5, help="Minimum sample size per published price cell")
    parser.add_argument("--ref-year", type=int, default=CURRENT_REF_YEAR, help="Reference year for machine age")
    parser.add_argument("--output", required=True, help="Output JSON path")
    args = parser.parse_args()

    country_map = fetch_country_lookup(args.db)
    records, counters = fetch_records(args.db, args.eur_pln, args.eur_usd, args.ref_year, country_map)
    payload = build_index_payload(
        records=records,
        counters=counters,
        quarter=args.quarter,
        fx_date=args.fx_date,
        eur_pln=args.eur_pln,
        eur_usd=args.eur_usd,
        min_n=args.min_n,
        ref_year=args.ref_year,
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    s = payload["summary"]
    print(f"Wrote anonymized index to {out_path}")
    print(f"  Total public listings: {s['total_public_listings']} (active={s['active_listings']}, sold={s['sold_listings']})")
    print(f"  Priced included:       {s['priced_listings_included']} (VAT normalized={s['gross_vat_normalized']})")
    print(f"  YOM coverage:          {s['priced_with_yom']} / {s['priced_listings_included']} ({s['priced_with_yom_pct']}%) "
          f"[col={s['year_from_column']}, text={s['year_from_explicit_text']}]")
    print(f"  Published:             {s['sectors_published']} sectors, {s['categories_published']} categories "
          f"({s['categories_suppressed_low_n']} suppressed n<{args.min_n}), {s['brands_published']} brands")
    print(f"  Overall median EUR:    {s['overall_price_stats']['median_eur']:,} "
          f"(IQR {s['overall_price_stats']['p25_eur']:,}–{s['overall_price_stats']['p75_eur']:,})")
    print(f"  Depreciation curves:   {len(payload['depreciation_curves'])}")
    print(f"  Countries reported:    {len(payload['countries'])}")


if __name__ == "__main__":
    main()

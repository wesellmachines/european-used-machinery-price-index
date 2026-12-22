"""Automated validation tests for European Used Machinery Price Index."""

from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CHARTS = ROOT / "charts"
SCHEMA_PATH = ROOT / "schema" / "index.schema.json"
INDEX_PATH = DATA / "index.json"

FORBIDDEN_KEYS = {
    "id",
    "ident",
    "email",
    "phone",
    "seller",
    "company_id",
    "city",
    "address",
    "ip",
    "serial",
    "serial_number",
    "title",
    "uid",
}

EXPECTED_SVGS = [
    "sector-median-prices.svg",
    "top-categories-prices.svg",
    "depreciation-curve.svg",
    "quarterly-volume.svg",
    "geographic-distribution.svg",
    "condition-price-multiplier.svg",
]


@pytest.fixture(scope="module")
def index_data() -> dict:
    return json.loads(INDEX_PATH.read_text(encoding="utf-8"))


def test_json_schema_valid(index_data: dict) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(instance=index_data, schema=schema)


def test_k_anonymity_floor_and_quantile_ordering(index_data: dict) -> None:
    min_n = index_data["methodology"]["min_sample_size_n"]
    assert min_n >= 5

    def check_item(item: dict, floor: int) -> None:
        assert item["n"] >= floor
        assert item["p10_eur"] <= item["p25_eur"] <= item["median_eur"] <= item["p75_eur"] <= item["p90_eur"]
        assert item["iqr_eur"] == item["p75_eur"] - item["p25_eur"]

    for sec in index_data["sectors"]:
        check_item(sec, min_n)
    for cat in index_data["categories"]:
        check_item(cat, min_n)
    for cond in index_data["conditions"]:
        check_item(cond, min_n)
    for brand in index_data["top_brands"]:
        check_item(brand, index_data["methodology"]["min_brand_sample_size_n"])
    for curve in index_data["depreciation_curves"]:
        for b in curve["buckets"]:
            check_item(b, min_n)

    for c in index_data["countries"]:
        if c["median_eur"] is not None:
            assert (c["priced_n"] or 0) >= min_n


def test_no_pii_or_listing_ids(index_data: dict) -> None:
    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                assert k.lower() not in FORBIDDEN_KEYS, f"Forbidden key found: {k}"
                walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(index_data)

    raw_text = INDEX_PATH.read_text(encoding="utf-8")
    # Ensure no emails leaked into index.json
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", raw_text), "Email pattern found in index.json"
    # Ensure no WSM listing URLs (individual offers) leaked
    assert not re.search(r"wesellmachines\.com/[^\"']*-a\d+\.html", raw_text), "Individual listing URL leaked"


def test_csv_row_parity(index_data: dict) -> None:
    with (DATA / "sectors.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == len(index_data["sectors"])
    with (DATA / "index.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == len(index_data["categories"])
    with (DATA / "countries.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == len(index_data["countries"])
    with (DATA / "quarterly_volume.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == len(index_data["quarterly_volume"])
    expected_dep_rows = sum(len(c["buckets"]) for c in index_data["depreciation_curves"])
    with (DATA / "depreciation.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == expected_dep_rows


def test_history_snapshot_matches_current(index_data: dict) -> None:
    q = index_data["quarter"]
    hist_path = DATA / "history" / f"{q}.json"
    assert hist_path.exists(), f"Missing archived snapshot: {hist_path}"
    assert json.loads(hist_path.read_text(encoding="utf-8")) == index_data


def test_svgs_are_valid_xml() -> None:
    for name in EXPECTED_SVGS:
        p = CHARTS / name
        assert p.exists(), f"Missing SVG chart: {name}"
        content = p.read_text(encoding="utf-8")
        assert len(content) > 1000, f"SVG looks unexpectedly small: {name}"
        root = ET.fromstring(content)
        assert root.tag.endswith("svg"), f"Root tag is not <svg>: {name}"


def test_report_exists_and_references_all_svgs(index_data: dict) -> None:
    report = ROOT / "reports" / f"{index_data['quarter']}.md"
    assert report.exists()
    text = report.read_text(encoding="utf-8")
    for name in EXPECTED_SVGS:
        assert f"../charts/{name}" in text, f"Report missing chart reference: {name}"

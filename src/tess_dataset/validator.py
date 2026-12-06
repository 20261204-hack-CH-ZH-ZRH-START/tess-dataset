"""Deterministic regulatory & cross-reference validator for Tess datasets."""

from __future__ import annotations

from dataclasses import dataclass
import json
import sys
from typing import Any

from tess_dataset.config import Config
from tess_dataset.loader import DatasetBundle, load_dataset_bundle

CORE_VACCINE_IDS: tuple[str, ...] = (
    "influenza",
    "covid19",
    "fsme",
    "herpes_zoster",
    "dtpa",
    "pneumococcal",
    "meningococcal",
    "rsv",
)
BONUS_VACCINE_IDS: tuple[str, ...] = (
    "mmr",
    "varicella",
    "hepatitis_b",
    "hepatitis_a",
    "hpv",
    "rabies",
)
EXPECTED_CLOCKS: dict[str, str] = {
    "frozen_date": "2026-12-02",
    "eval_date": "2026-12-05",
    "klv_effective_date": "2027-01-01",
}
EXPECTED_LANGUAGES: tuple[str, ...] = ("EN", "ES", "DE", "FR", "IT")
EXPECTED_CONFLICTS: frozenset[str] = frozenset(
    {"NE|herpes_zoster", "NE|pneumococcal", "NE|meningococcal"}
)
EXPECTED_PHYSICIAN_TRIGGERS: frozenset[str] = frozenset(
    {
        "immunodeficiency",
        "unknown_vaccination_status",
        "pregnancy",
        "live_vaccine_first_dose",
        "post_exposure_non_tetanus",
        "dtp_primary_catchup_lt3",
        "mpox",
        "age_under_16",
    }
)


@dataclass(frozen=True)
class ValidationReport:
    """Structured result of running all regulatory and referential checks."""

    valid: bool
    errors: tuple[str, ...]
    summary: dict[str, Any]


def _check_clocks(bundle: DatasetBundle, errors: list[str]) -> None:
    datasets = (
        ("cantonal_rules", bundle.cantonal_rules),
        ("sources_catalog", bundle.sources_catalog),
        ("vaccine_clinical_rules", bundle.vaccine_clinical_rules),
        ("booklets_ground_truth", bundle.booklets_ground_truth),
        ("eval_golden_cases", bundle.eval_golden_cases),
    )
    for name, payload in datasets:
        if payload.get("clocks") != EXPECTED_CLOCKS:
            errors.append(f"{name}: clocks mismatch {payload.get('clocks')}")


def _check_cantonal_invariants(bundle: DatasetBundle, errors: list[str]) -> None:
    cr = bundle.cantonal_rules
    rules = cr.get("rules", [])
    if len(rules) != 208 or len(cr.get("cantons", [])) != 26:
        errors.append("cantonal_rules: expected 208 rules and 26 cantons")
    if len(cr.get("overview", [])) != 26 or len(cr.get("national_2027", [])) != 8:
        errors.append("cantonal_rules: expected 26 overview rows and 8 national_2027 rows")
    conflicts = {r["canonical_key"] for r in rules if r.get("cantonal_prevails_conflict")}
    if conflicts != EXPECTED_CONFLICTS:
        errors.append(f"cantonal_rules: unexpected conflict keys {sorted(conflicts)}")
    _check_cantonal_rows(rules, errors)


def _check_cantonal_rows(rules: list[dict[str, Any]], errors: list[str]) -> None:
    valid_statuses = {"allowed", "follow_up_only", "not_in_cantonal_list"}
    for row in rules:
        if row.get("vaccine_id") not in CORE_VACCINE_IDS:
            errors.append(f"Invalid vaccine_id in {row.get('key')}")
        if row.get("permission_status") not in valid_statuses:
            errors.append(f"Invalid permission_status in {row.get('key')}")
        if row.get("min_age") not in (16, 65, None):
            errors.append(f"Invalid min_age in {row.get('key')}")
        _check_polio_ipv_rule(row, errors)


def _check_polio_ipv_rule(row: dict[str, Any], errors: list[str]) -> None:
    canton = row.get("canton")
    vid = row.get("vaccine_id")
    ipv = row.get("polio_ipv_allowed")
    perm = row.get("permission_status")
    if vid != "dtpa" and ipv is not None:
        errors.append(f"{row.get('canonical_key')}: non-dtpa row must have polio_ipv_allowed=None")
    elif vid == "dtpa":
        expected = False if (canton in {"FR", "VD"} or perm == "not_in_cantonal_list") else True
        if ipv is not expected:
            errors.append(f"{row.get('canonical_key')}: expected polio_ipv_allowed={expected}, got {ipv}")


def _check_sources_catalog(bundle: DatasetBundle, errors: list[str]) -> set[str]:
    sc = bundle.sources_catalog
    sources = sc.get("sources", [])
    source_ids = {s["id"] for s in sources}
    if len(sources) != 22:
        errors.append(f"sources_catalog: expected 22 sources, got {len(sources)}")
    for doc_id in ("D01", "D02", "D03", "D04", "D05", "T01", "L01", "L02", "L03", "L04"):
        if doc_id not in source_ids:
            errors.append(f"sources_catalog: missing required source {doc_id}")
    for passage in sc.get("passages", []):
        langs = tuple(passage.get("localized_summaries", {}).keys())
        if set(langs) != set(EXPECTED_LANGUAGES):
            errors.append(f"Passage {passage.get('passage_id')} missing localized languages")
    return source_ids


def _check_clinical_rules(bundle: DatasetBundle, errors: list[str]) -> None:
    vc = bundle.vaccine_clinical_rules
    core_ids = tuple(v["vaccine_id"] for v in vc.get("core_vaccines", []))
    bonus_ids = tuple(v["vaccine_id"] for v in vc.get("bonus_vaccines", []))
    triggers = {t["trigger_id"] for t in vc.get("federal_physician_order_triggers", [])}
    if core_ids != CORE_VACCINE_IDS:
        errors.append(f"vaccine_clinical_rules: core vaccine mismatch {core_ids}")
    if bonus_ids != BONUS_VACCINE_IDS:
        errors.append(f"vaccine_clinical_rules: bonus vaccine mismatch {bonus_ids}")
    if triggers != EXPECTED_PHYSICIAN_TRIGGERS:
        errors.append(f"vaccine_clinical_rules: trigger mismatch {sorted(triggers)}")


def _check_booklets_and_cases(
    bundle: DatasetBundle, source_ids: set[str], errors: list[str]
) -> None:
    booklets = bundle.booklets_ground_truth.get("booklets", [])
    booklet_ids = [b["booklet_id"] for b in booklets]
    if booklet_ids != ["B1", "B2", "B3", "B4", "B5"]:
        errors.append(f"booklets_ground_truth: expected B1..B5, got {booklet_ids}")
    for booklet in booklets:
        if set(booklet.get("core_assessments", {}).keys()) != set(CORE_VACCINE_IDS):
            errors.append(f"{booklet['booklet_id']}: missing core_assessments")
    cases = bundle.eval_golden_cases.get("cases", [])
    expected_case_ids = [f"V{i:02d}" for i in range(1, 13)]
    if [c["case_id"] for c in cases] != expected_case_ids:
        errors.append("eval_golden_cases: expected V01..V12")
    for case in cases:
        unknown = set(case.get("expected", {}).get("source_ids", [])) - source_ids
        if unknown:
            errors.append(f"{case['case_id']}: unknown source_ids {sorted(unknown)}")


def build_summary(bundle: DatasetBundle, valid: bool, error_count: int) -> dict[str, Any]:
    """Build a compact JSON-serializable summary of all dataset counts and clocks."""
    return {
        "valid": valid,
        "error_count": error_count,
        "clocks": EXPECTED_CLOCKS,
        "supported_languages": list(EXPECTED_LANGUAGES),
        "counts": {
            "cantonal_rules": len(bundle.cantonal_rules.get("rules", [])),
            "cantons": len(bundle.cantonal_rules.get("cantons", [])),
            "national_2027_rules": len(bundle.cantonal_rules.get("national_2027", [])),
            "cantonal_prevails_conflicts": sum(
                1 for r in bundle.cantonal_rules.get("rules", []) if r.get("cantonal_prevails_conflict")
            ),
            "sources": len(bundle.sources_catalog.get("sources", [])),
            "curated_passages": len(bundle.sources_catalog.get("passages", [])),
            "core_vaccines": len(bundle.vaccine_clinical_rules.get("core_vaccines", [])),
            "bonus_vaccines": len(bundle.vaccine_clinical_rules.get("bonus_vaccines", [])),
            "booklets": len(bundle.booklets_ground_truth.get("booklets", [])),
            "eval_golden_cases": len(bundle.eval_golden_cases.get("cases", [])),
        },
    }


def validate_bundle(bundle: DatasetBundle) -> ValidationReport:
    """Validate every regulatory, clinical, booklet, and cross-reference invariant."""
    errors: list[str] = []
    _check_clocks(bundle, errors)
    _check_cantonal_invariants(bundle, errors)
    source_ids = _check_sources_catalog(bundle, errors)
    _check_clinical_rules(bundle, errors)
    _check_booklets_and_cases(bundle, source_ids, errors)
    valid = len(errors) == 0
    return ValidationReport(
        valid=valid,
        errors=tuple(errors),
        summary=build_summary(bundle, valid=valid, error_count=len(errors)),
    )


def main() -> int:
    """CLI entrypoint to validate the dataset bundle and print a JSON report."""
    cfg = Config.from_env()
    bundle = load_dataset_bundle(cfg.data_dir)
    report = validate_bundle(bundle)
    print(json.dumps({"valid": report.valid, "errors": report.errors, "summary": report.summary}, indent=2))
    return 0 if report.valid else 1


if __name__ == "__main__":
    sys.exit(main())

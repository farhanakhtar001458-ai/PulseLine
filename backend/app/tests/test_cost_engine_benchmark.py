"""US SPARCS research benchmark: runs, reports USD, and refuses to become an INR price."""
from __future__ import annotations

import csv

import pytest

from app.ml.engine import sparcs_benchmark as bench

HEADER = ["Age Group", "Gender", "Race", "Ethnicity", "Length of Stay", "Type of Admission",
          "APR Severity of Illness Code", "APR Severity of Illness Description",
          "APR Risk of Mortality", "APR Medical Surgical Description", "Payment Typology 1",
          "Health Service Area", "Hospital County", "Birth Weight", "CCS Diagnosis Code",
          "APR DRG Code", "APR MDC Code", "Total Costs"]


def _write_sample(path, rows: int = 60):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        for index in range(rows):
            severity = 1 + index % 4
            writer.writerow(["50 to 69", "M", "White", "Not Span/Hispanic", 1 + index % 9,
                             "Emergency", severity, ["Minor", "Moderate", "Major", "Extreme"][severity - 1],
                             "Minor", "Medical", "Medicare", "New York City", "New York",
                             0, 100 + index % 40, 200 + index % 50, 5, 2000.0 + severity * 4000 + index])
    return path


def test_benchmark_refuses_to_emit_inr():
    with pytest.raises(bench.BenchmarkNotServable):
        bench.to_inr(12345.0)
    with pytest.raises(bench.BenchmarkNotServable):
        bench.to_inr(12345.0, rate=83.0)


def test_availability_note_states_market_currency_and_serving_policy():
    note = bench.availability_note()
    assert note["market"] == "US-NY"
    assert note["currency"] == "USD"
    assert note["served_for_estimates"] is False
    assert note["label"] == "research_benchmark_only"
    assert note["pulse currency"] == "INR"
    assert note["upstream_trust_trajectory"]["admission"]["r2"] < 0.2
    assert note["upstream_trust_trajectory"]["discharge"]["r2"] > 0.8


def test_benchmark_runs_on_a_sample_and_stays_usd(tmp_path):
    sample = _write_sample(tmp_path / "sparcs_sample.csv")
    result = bench.run_benchmark(sample, max_rows=60)
    assert result["status"] == "research_benchmark"
    assert result["served_for_estimates"] is False
    assert result["market"] == "US-NY"
    assert result["currency"] == "USD"
    assert result["pulse_currency"] == "INR"
    assert "usd" not in {key.lower() for key in result["metrics"]}
    assert result["metrics"]["n_test"] > 0
    assert result["metrics"]["mae"] > 0
    assert result["interval"]["coverage"] is not None


def test_missing_sample_file_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        bench.run_benchmark(tmp_path / "absent.csv")


def test_benchmark_output_is_not_importable_as_a_price_row(tmp_path):
    """Nothing from the benchmark may look like a PulseLine pricing record."""
    sample = _write_sample(tmp_path / "sparcs_sample.csv", rows=30)
    result = bench.run_benchmark(sample, max_rows=30)
    for forbidden in ("standard_price", "discounted_price", "effective_price_inr", "service_key"):
        assert forbidden not in result
    assert "USD totals" in " ".join(result["notes"])

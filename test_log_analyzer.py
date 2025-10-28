"""
Unit and integration tests for the log analyzer script.

This file will contain tests for loading patterns, parsing timestamps, and the main analysis logic.
"""

import pytest
import json
import re
from pathlib import Path
from datetime import datetime

from log_analyzer import load_patterns_from_file, LogAnalyzer

# Define the path to the test data directory
TEST_DATA_DIR = Path(__file__).parent / "data"


@pytest.fixture
def patterns_file(tmp_path):
    """Fixture to create a patterns.json file for testing."""
    def _create_file(content):
        p = tmp_path / "patterns.json"
        p.write_text(json.dumps(content))
        return str(p)
    return _create_file


def test_load_patterns_from_file_success():
    """T005: Tests loading a valid patterns file."""
    patterns_path = str(TEST_DATA_DIR / "patterns.json")
    patterns = load_patterns_from_file(patterns_path)
    assert isinstance(patterns, list)
    assert len(patterns) == 2
    assert patterns[0]["name"] == "UserLogin"


def test_load_patterns_from_file_not_found(capsys):
    """T005: Tests loading a non-existent patterns file, expecting a SystemExit."""
    with pytest.raises(SystemExit) as e:
        load_patterns_from_file("non_existent_file.json")
    assert e.value.code == 1
    captured = capsys.readouterr()
    assert "ERROR: Patterns file not found" in captured.err


def test_load_patterns_from_file_invalid_json(patterns_file, capsys):
    """T005: Tests loading a malformed JSON patterns file."""
    p_file = Path(patterns_file([]))
    p_file.write_text("this is not json")
    with pytest.raises(SystemExit) as e:
        load_patterns_from_file(str(p_file))
    assert e.value.code == 1
    captured = capsys.readouterr()
    assert "ERROR: Invalid JSON" in captured.err


def test_log_analyzer_init_success():
    """T005: Tests successful initialization of LogAnalyzer with valid patterns."""
    patterns = load_patterns_from_file(str(TEST_DATA_DIR / "patterns.json"))
    analyzer = LogAnalyzer(patterns)
    assert len(analyzer.operations) == 2
    assert analyzer.operations[0]["name"] == "UserLogin"
    assert isinstance(analyzer.operations[0]["start_re"], re.Pattern)


def test_log_analyzer_init_missing_key(capsys):
    """T005: Tests LogAnalyzer init with a pattern missing a required key."""
    patterns = [{"name": "Test"}]  # Missing other keys
    with pytest.raises(SystemExit) as e:
        LogAnalyzer(patterns)
    assert e.value.code == 1
    captured = capsys.readouterr()
    assert "ERROR: Missing key" in captured.err


def test_parse_timestamp():
    """T006: Tests the _parse_timestamp helper method for valid and invalid formats."""
    analyzer = LogAnalyzer([])  # No patterns needed for this test
    ts_str = "2023-10-27 10:00:00,123"
    ts_format = "%Y-%m-%d %H:%M:%S,%f"
    expected_dt = datetime(2023, 10, 27, 10, 0, 0, 123000)
    assert analyzer._parse_timestamp(ts_str, ts_format) == expected_dt

    # Test invalid format
    assert analyzer._parse_timestamp("invalid-date", ts_format) is None


def test_analyze_log_file_integration():
    """T007: Tests the full analysis of a sample log file."""
    patterns_path = str(TEST_DATA_DIR / "patterns.json")
    log_file_path = str(TEST_DATA_DIR / "sample.log")

    patterns = load_patterns_from_file(patterns_path)
    analyzer = LogAnalyzer(patterns)
    analyzer.analyze_log_file(log_file_path)
    results = analyzer.get_results()

    # --- Assertions for UserLogin ---
    assert "UserLogin" in results
    assert len(results["UserLogin"]) == 2
    # Alice's login: 10:00:03,500 - 10:00:00,100 = 3.4s
    assert results["UserLogin"][0]["id"] == "alice"
    assert results["UserLogin"][0]["duration_seconds"] == pytest.approx(3.4)
    # Bob's login: 10:01:10,000 - 10:01:00,000 = 10.0s
    assert results["UserLogin"][1]["id"] == "bob"
    assert results["UserLogin"][1]["duration_seconds"] == pytest.approx(10.0)

    # --- Assertions for DatabaseQuery ---
    assert "DatabaseQuery" in results
    assert len(results["DatabaseQuery"]) == 2
    # First query: 10:00:02 - 10:00:01 = 1.0s
    assert results["DatabaseQuery"][0]["id"] == "SELECT * FROM users WHERE id = 1"
    assert results["DatabaseQuery"][0]["duration_seconds"] == pytest.approx(1.0)
    # Second query: 10:01:15 - 10:01:05 = 10.0s
    assert results["DatabaseQuery"][1]["id"] == "SELECT * FROM products"
    assert results["DatabaseQuery"][1]["duration_seconds"] == pytest.approx(10.0)

    # --- Assertions for active operations that never finished ---
    assert "alice" in analyzer.active_operations["UserLogin"]
    assert "charlie" in analyzer.active_operations["UserLogin"]
#!/usr/bin/env python3

"""
log_analyzer.py

A command-line tool to analyze log files and measure the duration of operations
based on user-defined start and end log patterns.

This script processes log files line by line to ensure efficient memory usage,
making it suitable for large log files. It supports flexible pattern matching
using regular expressions and can output results in human-readable or JSON format.

Usage:
    python3 log_analyzer.py --log-files <file1> [<file2> ...] --patterns-file <patterns.json> [--output-format <format>]

Example patterns.json:
```json
[
  {
    "name": "UserLogin",
    "start_pattern": "(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2},\\d{3}) INFO User login initiated for user: (\\w+)",
    "end_pattern": "(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2},\\d{3}) INFO User login completed for user: (\\w+)",
    "id_group": 2,
    "timestamp_group": 1,
    "timestamp_format": "%Y-%m-%d %H:%M:%S,%f"
  },
  {
    "name": "DatabaseQuery",
    "start_pattern": "(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}) DEBUG Executing query: (.*)",
    "end_pattern": "(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}) DEBUG Query executed in \\d+ms for query: (.*)",
    "id_group": 2,
    "timestamp_group": 1,
    "timestamp_format": "%Y-%m-%d %H:%M:%S"
  }
]
```

The `patterns.json` file should contain a list of operation definitions.
Each definition must include:
- `name`: A descriptive name for the operation.
- `start_pattern`: A regex to match the start of the operation.
- `end_pattern`: A regex to match the end of the operation.
- `id_group`: The 1-based index of the regex capture group that uniquely identifies the operation instance (e.g., a user ID, a request ID).
- `timestamp_group`: The 1-based index of the regex capture group that contains the timestamp.
- `timestamp_format`: The `strftime` format string for parsing the timestamp.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from collections import defaultdict


class LogAnalyzer:
    """
    Analyzes log files to measure the duration of operations.
    """

    def __init__(self, patterns_config):
        """
        Initializes the LogAnalyzer with operation patterns.

        Args:
            patterns_config (list): A list of dictionaries, each defining an operation.
        """
        self.operations = []
        for op_def in patterns_config:
            try:
                self.operations.append({
                    "name": op_def["name"],
                    "start_re": re.compile(op_def["start_pattern"]),
                    "end_re": re.compile(op_def["end_pattern"]),
                    "id_group": op_def["id_group"],
                    "timestamp_group": op_def["timestamp_group"],
                    "timestamp_format": op_def["timestamp_format"]
                })
            except re.error as e:
                self._log_error(f"Invalid regex in patterns file for operation '{op_def.get('name', 'unknown')}': {e}")
                sys.exit(1)
            except KeyError as e:
                self._log_error(f"Missing key in patterns file for operation '{op_def.get('name', 'unknown')}': {e}")
                sys.exit(1)

        # Stores active operations: {operation_name: {operation_id: start_timestamp}}
        self.active_operations = defaultdict(dict)
        # Stores completed durations: {operation_name: [{id: ..., duration: ...}]}
        self.completed_durations = defaultdict(list)

    def _parse_timestamp(self, timestamp_str, fmt):
        """
        Parses a timestamp string into a datetime object.
        """
        try:
            return datetime.strptime(timestamp_str, fmt)
        except ValueError:
            self._log_warning(f"Could not parse timestamp '{timestamp_str}' with format '{fmt}'. Skipping line.")
            return None

    def analyze_log_file(self, log_file_path):
        """
        Analyzes a single log file line by line.
        """
        self._log_info(f"Analyzing log file: {log_file_path}")
        try:
            with open(log_file_path, 'r', encoding='utf-8', errors='ignore') as f:
                for line_num, line in enumerate(f, 1):
                    self._process_log_line(line.strip(), log_file_path, line_num)
        except FileNotFoundError:
            self._log_error(f"Log file not found: {log_file_path}")
        except IOError as e:
            self._log_error(f"Error reading log file {log_file_path}: {e}")

    def _process_log_line(self, line, file_path, line_num):
        """
        Processes a single log line, checking for start and end patterns.
        """
        for op in self.operations:
            # Check for start pattern
            start_match = op["start_re"].search(line)
            if start_match:
                op_id = start_match.group(op["id_group"])
                timestamp_str = start_match.group(op["timestamp_group"])
                start_time = self._parse_timestamp(timestamp_str, op["timestamp_format"])
                if start_time:
                    if op_id in self.active_operations[op["name"]]:
                        self._log_warning(
                            f"Operation '{op['name']}' with ID '{op_id}' started again "
                            f"before previous instance ended. Overwriting start time. "
                            f"File: {file_path}, Line: {line_num}"
                        )
                    self.active_operations[op["name"]][op_id] = start_time
                return # Assume a line belongs to only one operation start/end

            # Check for end pattern
            end_match = op["end_re"].search(line)
            if end_match:
                op_id = end_match.group(op["id_group"])
                timestamp_str = end_match.group(op["timestamp_group"])
                end_time = self._parse_timestamp(timestamp_str, op["timestamp_format"])
                if end_time:
                    if op_id in self.active_operations[op["name"]]:
                        start_time = self.active_operations[op["name"]].pop(op_id)
                        duration = (end_time - start_time).total_seconds()
                        self.completed_durations[op["name"]].append({
                            "id": op_id,
                            "duration_seconds": duration,
                            "start_time": start_time.isoformat(),
                            "end_time": end_time.isoformat()
                        })
                    else:
                        self._log_warning(
                            f"Operation '{op['name']}' with ID '{op_id}' ended "
                            f"without a corresponding start. File: {file_path}, Line: {line_num}"
                        )
                return # Assume a line belongs to only one operation start/end

    def get_results(self):
        """
        Returns the analysis results.
        """
        return self.completed_durations

    def _log_info(self, message):
        """Logs an informational message to stderr."""
        print(f"INFO: {message}", file=sys.stderr)

    def _log_warning(self, message):
        """Logs a warning message to stderr."""
        print(f"WARNING: {message}", file=sys.stderr)

    def _log_error(self, message):
        """Logs an error message to stderr."""
        print(f"ERROR: {message}", file=sys.stderr)


def load_patterns_from_file(patterns_file_path):
    """
    Loads operation patterns from a JSON file.
    """
    try:
        with open(patterns_file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"ERROR: Patterns file not found: {patterns_file_path}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"ERROR: Invalid JSON in patterns file {patterns_file_path}: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: An unexpected error occurred loading patterns: {e}", file=sys.stderr)
        sys.exit(1)


def format_human_readable(results):
    """
    Formats the analysis results into a human-readable string.
    """
    output = []
    for op_name, durations in results.items():
        output.append(f"--- Operation: {op_name} ---")
        if not durations:
            output.append("  No completed operations found.")
            continue

        total_duration = sum(d["duration_seconds"] for d in durations)
        avg_duration = total_duration / len(durations) if durations else 0

        output.append(f"  Total instances: {len(durations)}")
        output.append(f"  Total duration: {total_duration:.3f} seconds")
        output.append(f"  Average duration: {avg_duration:.3f} seconds")
        output.append("  Individual durations:")
        for d in durations:
            output.append(f"    ID: {d['id']}, Duration: {d['duration_seconds']:.3f}s "
                          f"(Start: {d['start_time']}, End: {d['end_time']})")
        output.append("")
    return "\n".join(output)


def main():
    parser = argparse.ArgumentParser(
        description="Analyze log files to measure operation durations.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--log-files",
        nargs='+',
        required=True,
        help="One or more paths to log files to analyze."
    )
    parser.add_argument(
        "--patterns-file",
        required=True,
        help="Path to a JSON file defining start/end patterns for operations.\n"
             "See script docstring for example format."
    )
    parser.add_argument(
        "--output-format",
        choices=["human", "json"],
        default="human",
        help="Output format for the results (default: human)."
    )

    args = parser.parse_args()

    patterns_config = load_patterns_from_file(args.patterns_file)
    analyzer = LogAnalyzer(patterns_config)

    for log_file in args.log_files:
        analyzer.analyze_log_file(log_file)

    results = analyzer.get_results()

    if args.output_format == "json":
        print(json.dumps(results, indent=2))
    else:
        print(format_human_readable(results))


if __name__ == "__main__":
    main()
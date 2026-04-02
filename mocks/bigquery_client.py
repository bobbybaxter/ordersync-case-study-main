"""
Mock BigQuery client.

Provides a simple interface for loading and querying data.
Supports:
- insert_rows(): Load rows into tables
- query(): Run basic SELECT queries
- row_count(): Get table row counts

Note: This is a simplified mock. Complex SQL queries are not supported.
Use get_table() for complex filtering in Python.
"""

import copy
import re
from datetime import datetime, timezone


def _utc_iso_z() -> str:
    """UTC instant as ISO-8601 string with Z suffix (for mock metadata)."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class BigQueryError(Exception):
    """Raised on BigQuery errors."""

    pass


class BigQueryClient:
    """
    Mock BigQuery client for the OrderSync case study.

    Usage:
        bq = BigQueryClient()

        # Insert rows
        bq.insert_rows("orders_raw", [
            {"order_id": 123, "status": "confirmed", "total": 43.19, ...},
            {"order_id": 124, "status": "confirmed", "total": 75.59, ...},
        ])

        # Query back
        results = bq.query("SELECT * FROM orders_raw WHERE status = 'confirmed'")

        # Check counts
        count = bq.row_count("orders_raw")
    """

    def __init__(self):
        self._tables = {}  # table_name -> list of row dicts
        self._insert_log = []  # Track all inserts for observability

    def insert_rows(self, table: str, rows: list) -> dict:
        """
        Insert rows into a BigQuery table.

        Args:
            table: Table name (e.g., "orders_raw", "order_line_items").
            rows: List of dicts, each representing a row.

        Returns:
            dict with:
                - "table": table name
                - "rows_inserted": count of rows inserted
                - "errors": list of any per-row errors (empty if all succeeded)

        Raises:
            BigQueryError: If table name is invalid or rows are malformed.
        """
        if not table or not isinstance(table, str):
            raise BigQueryError("Invalid table name")
        if not isinstance(rows, list):
            raise BigQueryError("Rows must be a list of dicts")

        if table not in self._tables:
            self._tables[table] = []

        errors = []
        inserted = 0
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                errors.append({"index": i, "error": "Row must be a dict"})
                continue
            # Add metadata
            enriched = copy.deepcopy(row)
            enriched["_inserted_at"] = _utc_iso_z()
            self._tables[table].append(enriched)
            inserted += 1

        self._insert_log.append(
            {
                "table": table,
                "rows_attempted": len(rows),
                "rows_inserted": inserted,
                "errors": len(errors),
                "timestamp": _utc_iso_z(),
            }
        )

        return {
            "table": table,
            "rows_inserted": inserted,
            "errors": errors,
        }

    def query(self, sql: str) -> list:
        """
        Run a simple query against mock tables.

        Supports basic patterns:
            - SELECT * FROM table_name
            - SELECT * FROM table_name WHERE field = 'value'
            - SELECT * FROM table_name WHERE field = number
            - SELECT COUNT(*) FROM table_name

        This is intentionally limited — it's a mock, not a SQL engine.
        For complex queries, use get_table() and filter in Python.

        Args:
            sql: A simple SQL string.

        Returns:
            List of matching row dicts, or [{"count": N}] for COUNT queries.

        Raises:
            BigQueryError: If query can't be parsed or table doesn't exist.
        """
        sql = sql.strip()

        # COUNT query
        count_match = re.match(r"SELECT COUNT\(\*\) FROM (\w+)", sql, re.IGNORECASE)
        if count_match:
            table = count_match.group(1)
            if table not in self._tables:
                raise BigQueryError(f"Table '{table}' not found")
            return [{"count": len(self._tables[table])}]

        # SELECT * with optional WHERE
        select_match = re.match(r"SELECT \* FROM (\w+)(?:\s+WHERE\s+(\w+)\s*=\s*['\"]?([^'\"]+)['\"]?)?\s*$", sql, re.IGNORECASE)
        if select_match:
            table = select_match.group(1)
            if table not in self._tables:
                raise BigQueryError(f"Table '{table}' not found")

            rows = self._tables[table]

            # Apply WHERE filter if present
            if select_match.group(2):
                field = select_match.group(2)
                value = select_match.group(3)
                # Try numeric comparison
                try:
                    numeric_val = float(value)
                    rows = [r for r in rows if r.get(field) == numeric_val or r.get(field) == int(numeric_val)]
                except ValueError:
                    rows = [r for r in rows if str(r.get(field)) == value]

            return [copy.deepcopy(r) for r in rows]

        raise BigQueryError("Query not supported by mock. Use get_table() for complex filtering. Supported: SELECT * FROM table [WHERE field = value], SELECT COUNT(*) FROM table")

    def get_table(self, table: str) -> list:
        """
        Get all rows from a table. Useful for verification and testing.

        Args:
            table: Table name.

        Returns:
            List of all row dicts in the table, or empty list if table doesn't exist.
        """
        return [copy.deepcopy(r) for r in self._tables.get(table, [])]

    def row_count(self, table: str) -> int:
        """
        Get row count for a table.

        Args:
            table: Table name.

        Returns:
            Number of rows, or 0 if table doesn't exist.
        """
        return len(self._tables.get(table, []))

    def list_tables(self) -> list:
        """List all table names that have been created."""
        return list(self._tables.keys())

    def get_insert_log(self) -> list:
        """
        Return the log of all insert operations.
        Useful for the candidate to build observability features.

        Returns:
            List of dicts with table, rows_attempted, rows_inserted, errors, timestamp.
        """
        return copy.deepcopy(self._insert_log)

    def clear_table(self, table: str):
        """Clear all rows from a table. Useful for testing."""
        if table in self._tables:
            self._tables[table] = []

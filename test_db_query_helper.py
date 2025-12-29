#!/usr/bin/env python3
"""
Unit tests and examples for db_query_helper.py

This file demonstrates various usage patterns for the DBHelper class
and can be used to verify functionality.

Usage:
    python test_db_query_helper.py
"""

import sys
import unittest
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from database_utilities.db_query_helper import DBHelper, QueryType, OutputFormat, PermissionDenied


class TestQueryClassification(unittest.TestCase):
    """Test query classification logic."""

    def setUp(self):
        """Set up test fixtures."""
        self.db = DBHelper(auto_connect=False)

    def test_read_queries(self):
        """Test READ query classification."""
        read_queries = [
            "SELECT * FROM supplier",
            "  SELECT COUNT(*) FROM invoice WHERE status = 'pending'",
            "EXPLAIN SELECT * FROM message",
            "SHOW TABLES",
            "WITH cte AS (SELECT * FROM supplier) SELECT * FROM cte",
        ]

        for query in read_queries:
            with self.subTest(query=query):
                self.assertEqual(
                    self.db.classify_query(query),
                    QueryType.READ,
                    f"Query should be classified as READ: {query}"
                )

    def test_write_queries(self):
        """Test WRITE query classification."""
        write_queries = [
            "INSERT INTO supplier (name) VALUES ('Test')",
            "UPDATE invoice SET status = 'processed' WHERE id = 123",
            "DELETE FROM message WHERE id = 456",
            "  INSERT INTO ingredient (name, unit) VALUES ('Salt', 'kg')",
            "WITH cte AS (SELECT id FROM supplier WHERE active = false) DELETE FROM supplier WHERE id IN (SELECT id FROM cte)",
        ]

        for query in write_queries:
            with self.subTest(query=query):
                self.assertEqual(
                    self.db.classify_query(query),
                    QueryType.WRITE,
                    f"Query should be classified as WRITE: {query}"
                )

    def test_schema_queries(self):
        """Test SCHEMA query classification."""
        schema_queries = [
            "CREATE TABLE test (id INTEGER)",
            "ALTER TABLE supplier ADD COLUMN test VARCHAR(100)",
            "DROP TABLE test",
            "TRUNCATE TABLE message",
            "  CREATE INDEX idx_supplier_name ON supplier(name)",
        ]

        for query in schema_queries:
            with self.subTest(query=query):
                self.assertEqual(
                    self.db.classify_query(query),
                    QueryType.SCHEMA,
                    f"Query should be classified as SCHEMA: {query}"
                )

    def test_transaction_queries(self):
        """Test TRANSACTION query classification."""
        transaction_queries = [
            "BEGIN",
            "START TRANSACTION",
            "COMMIT",
            "ROLLBACK",
            "SAVEPOINT sp1",
        ]

        for query in transaction_queries:
            with self.subTest(query=query):
                self.assertEqual(
                    self.db.classify_query(query),
                    QueryType.TRANSACTION,
                    f"Query should be classified as TRANSACTION: {query}"
                )


class TestOutputFormatting(unittest.TestCase):
    """Test output formatting."""

    def setUp(self):
        """Set up test fixtures."""
        self.db = DBHelper(auto_connect=False)
        self.sample_data = [
            {'id': 1, 'name': 'Test Supplier 1', 'active': True},
            {'id': 2, 'name': 'Test Supplier 2', 'active': False},
            {'id': 3, 'name': 'Test Supplier 3', 'active': True},
        ]

    def test_json_format(self):
        """Test JSON output format."""
        output = self.db.format_results(self.sample_data, OutputFormat.JSON)
        self.assertIn('"id": 1', output)
        self.assertIn('"name": "Test Supplier 1"', output)
        self.assertIn('"active": true', output)

    def test_csv_format(self):
        """Test CSV output format."""
        output = self.db.format_results(self.sample_data, OutputFormat.CSV)
        lines = output.split('\n')
        self.assertEqual(len(lines), 4)  # Header + 3 data rows
        self.assertIn('id,name,active', lines[0])
        self.assertIn('1,Test Supplier 1,True', lines[1])

    def test_table_format(self):
        """Test TABLE output format."""
        output = self.db.format_results(self.sample_data, OutputFormat.TABLE)
        self.assertIn('id', output)
        self.assertIn('name', output)
        self.assertIn('active', output)
        self.assertIn('Test Supplier 1', output)
        self.assertIn('(3 rows)', output)

    def test_empty_results(self):
        """Test formatting empty results."""
        output = self.db.format_results([], OutputFormat.TABLE)
        self.assertEqual(output, "No results")

    def test_none_results(self):
        """Test formatting None results."""
        output = self.db.format_results(None, OutputFormat.TABLE)
        self.assertEqual(output, "No results")


class TestSessionManagement(unittest.TestCase):
    """Test session management."""

    def setUp(self):
        """Set up test fixtures."""
        self.db = DBHelper(auto_connect=False)

    def tearDown(self):
        """Clean up session file."""
        if hasattr(self, 'db'):
            self.db._cleanup_session()

    def test_session_initialization(self):
        """Test session is properly initialized."""
        session_info = self.db.get_session_info()
        self.assertIsNotNone(session_info['session_id'])
        self.assertIsNotNone(session_info['start_time'])
        self.assertFalse(session_info['write_permission_granted'])
        self.assertEqual(session_info['queries_executed'], 0)
        self.assertEqual(session_info['read_queries'], 0)
        self.assertEqual(session_info['write_queries'], 0)
        self.assertEqual(session_info['schema_queries'], 0)

    def test_session_persistence(self):
        """Test session data persists across instances."""
        # Set write permission on first instance
        self.db.session_data['write_permission_granted'] = True
        self.db.session_data['queries_executed'] = 5
        self.db._save_session()

        # Create new instance with same PID (simulating continuation)
        db2 = DBHelper(auto_connect=False)
        db2.session_id = self.db.session_id
        db2.session_file = self.db.session_file
        db2._load_session()

        # Verify data was loaded
        self.assertTrue(db2.session_data['write_permission_granted'])
        self.assertEqual(db2.session_data['queries_executed'], 5)

        # Cleanup
        db2._cleanup_session()


def example_library_usage():
    """
    Example: Using DBHelper as a Python library.

    This example shows how to import and use DBHelper in your Python code.
    """
    print("\n" + "="*70)
    print("EXAMPLE: Library Usage")
    print("="*70)

    # Example 1: Basic SELECT query
    print("\n1. Basic SELECT query (no permission needed):")
    print("-" * 70)
    print("from database_utilities.db_query_helper import DBHelper")
    print("")
    print("with DBHelper() as db:")
    print("    # Read queries execute immediately")
    print("    result = db.query('SELECT COUNT(*) as count FROM supplier')")
    print("    print(f\"Total suppliers: {result[0]['count']}\")")

    # Example 2: Write query with permission
    print("\n2. Write query (permission requested once):")
    print("-" * 70)
    print("with DBHelper() as db:")
    print("    # First write query prompts for permission")
    print("    db.query(\"UPDATE invoice SET status = 'processed' WHERE id = 123\")")
    print("    ")
    print("    # Subsequent write queries use same permission")
    print("    db.query(\"UPDATE invoice SET status = 'processed' WHERE id = 124\")")

    # Example 3: Schema change (always asks)
    print("\n3. Schema change (always asks for permission):")
    print("-" * 70)
    print("with DBHelper() as db:")
    print("    # Schema changes always prompt, even if write permission granted")
    print("    db.query(\"ALTER TABLE supplier ADD COLUMN notes TEXT\")")

    # Example 4: Read-only mode
    print("\n4. Read-only mode:")
    print("-" * 70)
    print("with DBHelper(read_only=True) as db:")
    print("    # Read queries work fine")
    print("    result = db.query('SELECT * FROM supplier LIMIT 5')")
    print("    ")
    print("    # Write queries will raise PermissionDenied")
    print("    try:")
    print("        db.query(\"UPDATE supplier SET active = true WHERE id = 1\")")
    print("    except PermissionDenied:")
    print("        print('Write operations blocked in read-only mode')")

    # Example 5: Parameterized queries (SQL injection prevention)
    print("\n5. Parameterized queries (prevents SQL injection):")
    print("-" * 70)
    print("with DBHelper() as db:")
    print("    # Use parameters instead of string concatenation")
    print("    supplier_name = 'Test Supplier'")
    print("    result = db.query(")
    print("        'SELECT * FROM supplier WHERE name = %s',")
    print("        params=(supplier_name,)")
    print("    )")

    # Example 6: Different output formats
    print("\n6. Different output formats:")
    print("-" * 70)
    print("from database_utilities.db_query_helper import OutputFormat")
    print("")
    print("with DBHelper() as db:")
    print("    result = db.query('SELECT * FROM supplier LIMIT 3')")
    print("    ")
    print("    # Table format (human-readable)")
    print("    print(db.format_results(result, OutputFormat.TABLE))")
    print("    ")
    print("    # JSON format (for APIs)")
    print("    json_output = db.format_results(result, OutputFormat.JSON)")
    print("    ")
    print("    # CSV format (for exports)")
    print("    csv_output = db.format_results(result, OutputFormat.CSV)")


def example_cli_usage():
    """
    Example: Command-line usage patterns.
    """
    print("\n" + "="*70)
    print("EXAMPLE: Command-Line Usage")
    print("="*70)

    examples = [
        ("Simple SELECT query",
         'python db_query_helper.py --query "SELECT COUNT(*) FROM supplier"'),

        ("Query with JSON output",
         'python db_query_helper.py --query "SELECT * FROM invoice LIMIT 5" --format json'),

        ("Query with CSV output",
         'python db_query_helper.py --query "SELECT name, active FROM supplier" --format csv'),

        ("Interactive mode",
         'python db_query_helper.py --interactive'),

        ("Interactive mode with read-only",
         'python db_query_helper.py --interactive --read-only'),

        ("Verbose logging",
         'python db_query_helper.py --query "SELECT version()" --verbose'),

        ("Specify project path",
         'python db_query_helper.py --project /path/to/project --query "SELECT 1"'),
    ]

    for i, (description, command) in enumerate(examples, 1):
        print(f"\n{i}. {description}:")
        print("-" * 70)
        print(f"$ {command}")


def example_interactive_commands():
    """
    Example: Interactive mode commands.
    """
    print("\n" + "="*70)
    print("EXAMPLE: Interactive Mode Commands")
    print("="*70)

    print("\nStart interactive mode:")
    print("$ python db_query_helper.py --interactive")
    print()
    print("Available commands:")
    print("-" * 70)

    commands = [
        ("SELECT * FROM supplier LIMIT 5", "Execute a query"),
        (".format json", "Change output format to JSON"),
        (".format table", "Change output format to table"),
        (".format csv", "Change output format to CSV"),
        (".session", "Show session statistics"),
        (".help", "Show help"),
        (".exit or .quit", "Exit interactive mode"),
    ]

    for command, description in commands:
        print(f"SQL> {command:<40} # {description}")


def print_permission_flow():
    """
    Explain the permission flow.
    """
    print("\n" + "="*70)
    print("PERMISSION FLOW EXPLANATION")
    print("="*70)

    print("\n1. READ Operations (Always Allowed):")
    print("-" * 70)
    print("   Query types: SELECT, EXPLAIN, SHOW, DESCRIBE")
    print("   Permission: None required")
    print("   Behavior: Executes immediately")
    print("   Example: SELECT * FROM supplier")

    print("\n2. WRITE Operations (One Permission Per Session):")
    print("-" * 70)
    print("   Query types: INSERT, UPDATE, DELETE")
    print("   Permission: Requested ONCE per session")
    print("   Behavior: First write prompts for permission,")
    print("             subsequent writes in same session use same permission")
    print("   Session tracked via: /tmp/db_query_session_{pid}.json")
    print("   Example: UPDATE invoice SET status = 'processed' WHERE id = 123")

    print("\n3. SCHEMA Operations (Always Require Permission):")
    print("-" * 70)
    print("   Query types: CREATE, ALTER, DROP, TRUNCATE, GRANT, REVOKE")
    print("   Permission: Requested EVERY TIME")
    print("   Behavior: Always prompts with warning, cannot be auto-approved")
    print("   Example: ALTER TABLE supplier ADD COLUMN notes TEXT")

    print("\n4. TRANSACTION Operations (Always Allowed):")
    print("-" * 70)
    print("   Query types: BEGIN, COMMIT, ROLLBACK, SAVEPOINT")
    print("   Permission: None required")
    print("   Behavior: Executes immediately")
    print("   Example: BEGIN")


def main():
    """Run all examples and tests."""
    print("\n" + "="*70)
    print("DATABASE QUERY HELPER - TESTS AND EXAMPLES")
    print("="*70)

    # Run unit tests
    print("\n" + "="*70)
    print("RUNNING UNIT TESTS")
    print("="*70)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(TestQueryClassification))
    suite.addTests(loader.loadTestsFromTestCase(TestOutputFormatting))
    suite.addTests(loader.loadTestsFromTestCase(TestSessionManagement))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    # Show examples
    example_library_usage()
    example_cli_usage()
    example_interactive_commands()
    print_permission_flow()

    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    print(f"Success: {result.wasSuccessful()}")
    print("="*70)

    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

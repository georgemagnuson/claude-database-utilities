# Database Query Helper - Quick Start Guide

## Installation

```bash
pip install python-dotenv psycopg2-binary
```

## Quick Usage

### Command Line

```bash
# Simple query
python db_query_helper.py --query "SELECT COUNT(*) FROM supplier"

# JSON output
python db_query_helper.py --query "SELECT * FROM invoice LIMIT 5" --format json

# Interactive mode
python db_query_helper.py --interactive

# Read-only mode (safe exploration)
python db_query_helper.py --interactive --read-only
```

### Python Library

```python
from database_utilities.db_query_helper import DBHelper

# Basic usage
with DBHelper() as db:
    result = db.query("SELECT * FROM supplier LIMIT 10")
    print(result)

# Read-only mode
with DBHelper(read_only=True) as db:
    result = db.query("SELECT * FROM invoice WHERE status = 'pending'")
```

## Permission Rules

| Query Type | Permission | When Prompted |
|------------|------------|---------------|
| SELECT, EXPLAIN | None | Never |
| INSERT, UPDATE, DELETE | Session | Once per session |
| CREATE, ALTER, DROP | Always | Every time |

## Interactive Commands

```
SQL> SELECT * FROM supplier LIMIT 5;     # Execute query
SQL> .format json                        # Change to JSON output
SQL> .session                            # Show statistics
SQL> .help                               # Show help
SQL> .exit                               # Exit
```

## Common Patterns

### Safe Queries (No Permission Needed)
```python
db.query("SELECT * FROM supplier")
db.query("SELECT COUNT(*) FROM invoice WHERE status = 'pending'")
db.query("EXPLAIN SELECT * FROM message")
```

### Write Queries (One Permission Per Session)
```python
# First write prompts for permission
db.query("UPDATE invoice SET status = 'processed' WHERE id = 123")

# Subsequent writes in same session don't prompt
db.query("UPDATE invoice SET status = 'processed' WHERE id = 124")
db.query("UPDATE invoice SET status = 'processed' WHERE id = 125")
```

### Schema Changes (Always Prompt)
```python
# ALWAYS prompts, even if write permission granted
db.query("ALTER TABLE supplier ADD COLUMN notes TEXT")
db.query("CREATE INDEX idx_supplier_name ON supplier(name)")
```

### Parameterized Queries (Prevent SQL Injection)
```python
# ✅ SAFE
name = "O'Malley's Foods"
db.query("SELECT * FROM supplier WHERE name = %s", params=(name,))

# ❌ UNSAFE
db.query(f"SELECT * FROM supplier WHERE name = '{name}'")
```

## Output Formats

```python
from database_utilities.db_query_helper import OutputFormat

result = db.query("SELECT * FROM supplier LIMIT 3")

# Table (human-readable)
print(db.format_results(result, OutputFormat.TABLE))

# JSON (API-friendly)
print(db.format_results(result, OutputFormat.JSON))

# CSV (export-friendly)
print(db.format_results(result, OutputFormat.CSV))
```

## Error Handling

```python
from database_utilities.db_query_helper import PermissionDenied
import psycopg2

try:
    with DBHelper() as db:
        db.query("UPDATE supplier SET active = true WHERE id = 1")
except PermissionDenied:
    print("User denied write permission")
except psycopg2.Error as e:
    print(f"Database error: {e}")
```

## Full Documentation

See `README_DB_QUERY_HELPER.md` for complete documentation.

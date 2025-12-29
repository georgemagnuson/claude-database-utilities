# Database Query Helper - Documentation

## Overview

The Database Query Helper (`db_query_helper.py`) is a comprehensive Python script that provides safe, controlled database access with an intelligent permission management system. It's designed to be token-efficient for AI agents while maintaining strong security practices.

**Created:** 2025-10-19
**Version:** 1.0.0
**Location:** `/database_utilities/db_query_helper.py`

---

## Features

### 1. Intelligent Permission System

The script automatically classifies queries and applies appropriate permission controls:

| Query Type | Examples | Permission Required | Behavior |
|------------|----------|---------------------|----------|
| **READ** | SELECT, EXPLAIN, SHOW | None | Execute immediately |
| **WRITE** | INSERT, UPDATE, DELETE | Once per session | Prompt on first write, then remember for session |
| **SCHEMA** | CREATE, ALTER, DROP, TRUNCATE | Every time | Always prompt with warning |
| **TRANSACTION** | BEGIN, COMMIT, ROLLBACK | None | Execute immediately |

### 2. Session Management

- Tracks permissions per session using temporary files
- Session file: `/tmp/db_query_session_{pid}.json`
- Persists write permission across multiple queries
- Automatically cleans up on exit
- Maintains query statistics

### 3. Safety Features

- **Read-only mode**: Blocks all write and schema operations
- **Parameterized queries**: Prevents SQL injection attacks
- **Transaction support**: Automatic commit/rollback
- **Query logging**: Audit trail sent to stderr
- **Error handling**: Comprehensive exception handling

### 4. Multiple Usage Modes

- **Single query mode**: Execute one query and exit
- **Interactive mode**: REPL-style interface
- **Python library**: Import and use in your code
- **Pipe mode**: Accept queries from stdin

### 5. Output Formats

- **TABLE**: Human-readable formatted tables
- **JSON**: Machine-readable JSON output
- **CSV**: Comma-separated values for exports

---

## Installation

### Prerequisites

```bash
pip install python-dotenv psycopg2-binary
```

### Environment Configuration

The script reads database credentials from `.env` file in project root:

```env
DB_NAME=your_database
DB_USER=your_username
DB_PASSWORD=your_password
DB_HOST=192.168.2.30
DB_PORT=5432
```

---

## Usage Examples

### Command-Line Interface

#### 1. Simple SELECT Query

```bash
python db_query_helper.py --query "SELECT COUNT(*) FROM supplier"
```

**Output:**
```
count
-----
42

(1 row)
```

#### 2. Query with JSON Output

```bash
python db_query_helper.py --query "SELECT * FROM invoice LIMIT 3" --format json
```

**Output:**
```json
[
  {
    "id": 1,
    "supplier_id": 5,
    "date": "2025-10-15",
    "total": 1250.50,
    "status": "pending"
  },
  ...
]
```

#### 3. Interactive Mode

```bash
python db_query_helper.py --interactive
```

**Interactive Session:**
```
======================================================================
DATABASE QUERY HELPER - INTERACTIVE MODE
======================================================================
Commands:
  .exit, .quit - Exit interactive mode
  .format [table|json|csv] - Change output format
  .session - Show session information
  .help - Show this help
======================================================================

SQL> SELECT COUNT(*) FROM supplier;
count
-----
42

(1 row)

SQL> .format json
Output format set to: json

SQL> SELECT * FROM supplier WHERE active = true LIMIT 2;
[
  {"id": 1, "name": "Fresh Foods Ltd", "active": true},
  {"id": 2, "name": "Quality Meats", "active": true}
]

SQL> .session
Session Information:
  Session ID: 12345
  Start Time: 2025-10-19T10:30:00
  Write Permission: Not granted
  Queries Executed: 3
    - Read: 3
    - Write: 0
    - Schema: 0

SQL> .exit
Goodbye!
```

#### 4. Read-Only Mode

```bash
python db_query_helper.py --interactive --read-only
```

This blocks all write and schema operations - useful for exploratory queries.

#### 5. Verbose Logging

```bash
python db_query_helper.py --query "SELECT version()" --verbose
```

Enables detailed logging to stderr for debugging.

---

### Python Library Usage

#### Example 1: Basic Usage

```python
from database_utilities.db_query_helper import DBHelper

# Context manager handles connection/disconnection
with DBHelper() as db:
    # Read queries execute immediately
    result = db.query("SELECT COUNT(*) as count FROM supplier")
    print(f"Total suppliers: {result[0]['count']}")
```

#### Example 2: Write Queries

```python
from database_utilities.db_query_helper import DBHelper

with DBHelper() as db:
    # First write query prompts for permission
    db.query("UPDATE invoice SET status = 'processed' WHERE id = 123")

    # Subsequent writes use same permission (no prompt)
    db.query("UPDATE invoice SET status = 'processed' WHERE id = 124")
    db.query("UPDATE invoice SET status = 'processed' WHERE id = 125")
```

**Permission Prompt (shown once):**
```
======================================================================
WRITE PERMISSION REQUEST
======================================================================
Query: UPDATE invoice SET status = 'processed' WHERE id = 123

This query will modify data in the database.
Grant WRITE permission for this session?
(Permission will apply to all write queries this session)
======================================================================
Allow write operations? [y/N]: y
✓ Write permission granted for this session
```

#### Example 3: Schema Changes

```python
from database_utilities.db_query_helper import DBHelper

with DBHelper() as db:
    # Schema changes ALWAYS prompt, even if write permission granted
    db.query("ALTER TABLE supplier ADD COLUMN notes TEXT")
```

**Permission Prompt (shown every time):**
```
======================================================================
⚠ SCHEMA CHANGE WARNING ⚠
======================================================================
Query: ALTER TABLE supplier ADD COLUMN notes TEXT

⚠ This query will modify the database schema!
⚠ This operation can affect the structure of your database.
======================================================================
Execute schema change? [y/N]:
```

#### Example 4: Parameterized Queries (SQL Injection Prevention)

```python
from database_utilities.db_query_helper import DBHelper

with DBHelper() as db:
    # ❌ BAD: String concatenation (vulnerable to SQL injection)
    # result = db.query(f"SELECT * FROM supplier WHERE name = '{user_input}'")

    # ✅ GOOD: Parameterized query (safe from SQL injection)
    supplier_name = "O'Malley's Foods"  # Note: Contains single quote
    result = db.query(
        "SELECT * FROM supplier WHERE name = %s",
        params=(supplier_name,)
    )
```

#### Example 5: Different Output Formats

```python
from database_utilities.db_query_helper import DBHelper, OutputFormat

with DBHelper() as db:
    result = db.query("SELECT * FROM supplier LIMIT 3")

    # Table format (default, human-readable)
    print(db.format_results(result, OutputFormat.TABLE))

    # JSON format (for APIs)
    json_output = db.format_results(result, OutputFormat.JSON)

    # CSV format (for exports)
    csv_output = db.format_results(result, OutputFormat.CSV)
```

#### Example 6: Read-Only Mode

```python
from database_utilities.db_query_helper import DBHelper, PermissionDenied

with DBHelper(read_only=True) as db:
    # Read queries work fine
    result = db.query("SELECT * FROM supplier LIMIT 5")

    # Write queries raise PermissionDenied exception
    try:
        db.query("UPDATE supplier SET active = true WHERE id = 1")
    except PermissionDenied as e:
        print(f"Blocked: {e}")
```

#### Example 7: Transaction Support

```python
from database_utilities.db_query_helper import DBHelper

with DBHelper() as db:
    try:
        # Start transaction
        db.query("BEGIN")

        # Execute multiple writes
        db.query("UPDATE invoice SET status = 'processing' WHERE id = 123")
        db.query("INSERT INTO audit_log (action, invoice_id) VALUES ('processed', 123)")

        # Commit transaction
        db.query("COMMIT")

    except Exception as e:
        # Rollback on error
        db.query("ROLLBACK")
        print(f"Transaction rolled back: {e}")
```

#### Example 8: Manual Connection Control

```python
from database_utilities.db_query_helper import DBHelper

# Don't auto-connect on initialization
db = DBHelper(auto_connect=False)

try:
    # Connect when ready
    db.connect()

    # Execute queries
    result = db.query("SELECT * FROM supplier")

finally:
    # Manually disconnect
    db.disconnect()
```

#### Example 9: Session Statistics

```python
from database_utilities.db_query_helper import DBHelper

with DBHelper() as db:
    # Execute some queries
    db.query("SELECT * FROM supplier LIMIT 10")
    db.query("SELECT * FROM invoice LIMIT 5")
    db.query("UPDATE invoice SET status = 'done' WHERE id = 1")

    # Get session statistics
    stats = db.get_session_info()
    print(f"Queries executed: {stats['queries_executed']}")
    print(f"Read queries: {stats['read_queries']}")
    print(f"Write queries: {stats['write_queries']}")
    print(f"Write permission granted: {stats['write_permission_granted']}")
```

---

## Permission Flow Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    Query Submitted                          │
└───────────────────────────┬─────────────────────────────────┘
                            │
                            ▼
                   ┌────────────────┐
                   │ Classify Query │
                   └────────┬───────┘
                            │
        ┌───────────────────┼───────────────────┐
        │                   │                   │
        ▼                   ▼                   ▼
   ┌─────────┐        ┌─────────┐        ┌──────────┐
   │  READ   │        │  WRITE  │        │  SCHEMA  │
   │ EXPLAIN │        │ INSERT  │        │  CREATE  │
   │  SHOW   │        │ UPDATE  │        │  ALTER   │
   └────┬────┘        │ DELETE  │        │  DROP    │
        │             └────┬────┘        └─────┬────┘
        │                  │                   │
        ▼                  ▼                   ▼
   ┌─────────┐      ┌──────────────┐    ┌──────────────┐
   │ Execute │      │ Permission   │    │ Permission   │
   │Immediate│      │ Granted This │    │ ALWAYS       │
   │         │      │ Session?     │    │ Required     │
   └─────────┘      └──────┬───────┘    └──────┬───────┘
                           │                   │
                     ┌─────┴─────┐             │
                     │           │             │
                    Yes         No             │
                     │           │             │
                     ▼           ▼             ▼
              ┌─────────┐  ┌──────────┐  ┌──────────┐
              │ Execute │  │  Prompt  │  │  Prompt  │
              │         │  │   User   │  │   User   │
              └─────────┘  └────┬─────┘  └────┬─────┘
                                │             │
                          ┌─────┴─────┐ ┌─────┴─────┐
                          │           │ │           │
                         Yes         No Yes        No
                          │           │ │           │
                          ▼           ▼ ▼           ▼
                    ┌─────────┐  ┌──────────────────┐
                    │ Execute │  │ Raise Permission │
                    │  & Save │  │     Denied       │
                    │Permission│  │                  │
                    └─────────┘  └──────────────────┘
```

---

## Query Classification Rules

### READ Queries (No Permission)
- `SELECT` - Query data
- `EXPLAIN` - Query execution plans
- `SHOW` - Show database settings
- `DESCRIBE` - Describe table structure
- `WITH ... SELECT` - Common Table Expressions with SELECT

### WRITE Queries (Session Permission)
- `INSERT` - Insert new records
- `UPDATE` - Update existing records
- `DELETE` - Delete records
- `COPY` - Bulk data operations
- `WITH ... INSERT/UPDATE/DELETE` - CTEs with write operations

### SCHEMA Queries (Always Require Permission)
- `CREATE` - Create tables, indexes, etc.
- `ALTER` - Modify table structure
- `DROP` - Delete tables, indexes, etc.
- `TRUNCATE` - Remove all rows from table
- `RENAME` - Rename database objects
- `GRANT` - Grant permissions
- `REVOKE` - Revoke permissions

### TRANSACTION Queries (No Permission)
- `BEGIN` - Start transaction
- `START TRANSACTION` - Start transaction
- `COMMIT` - Commit transaction
- `ROLLBACK` - Rollback transaction
- `SAVEPOINT` - Create savepoint

---

## Session Management

### Session File Location
```
/tmp/db_query_session_{process_id}.json
```

### Session Data Structure
```json
{
  "session_id": 12345,
  "start_time": "2025-10-19T10:30:00.123456",
  "write_permission_granted": true,
  "queries_executed": 15,
  "read_queries": 10,
  "write_queries": 4,
  "schema_queries": 1
}
```

### Session Lifecycle
1. **Start**: Session file created on first query
2. **Active**: Permission status and statistics tracked
3. **End**: Session file deleted on disconnect
4. **Persistence**: Session persists across multiple script invocations within same process

---

## Interactive Mode Commands

| Command | Description |
|---------|-------------|
| `SQL>` | Execute any SQL query |
| `.exit` or `.quit` | Exit interactive mode |
| `.format table` | Set output format to table |
| `.format json` | Set output format to JSON |
| `.format csv` | Set output format to CSV |
| `.session` | Show session statistics |
| `.help` | Show help message |

---

## Error Handling

### Exception Types

```python
from database_utilities.db_query_helper import PermissionDenied
import psycopg2

try:
    with DBHelper() as db:
        db.query("DROP TABLE important_data")
except PermissionDenied as e:
    print(f"Permission denied: {e}")
except psycopg2.Error as e:
    print(f"Database error: {e}")
except FileNotFoundError as e:
    print(f"Configuration error: {e}")
except Exception as e:
    print(f"Unexpected error: {e}")
```

### Common Errors

| Error | Cause | Solution |
|-------|-------|----------|
| `FileNotFoundError: .env file` | Missing .env file | Create .env with DB credentials |
| `PermissionDenied` | User denied permission | Grant permission or use read-only queries |
| `psycopg2.OperationalError` | Cannot connect to DB | Check DB credentials and network |
| `RuntimeError: Not connected` | Query before connect() | Ensure connection established |

---

## Best Practices

### 1. Use Context Manager
```python
# ✅ GOOD: Auto-cleanup
with DBHelper() as db:
    result = db.query("SELECT * FROM supplier")

# ❌ BAD: Manual cleanup (error-prone)
db = DBHelper()
result = db.query("SELECT * FROM supplier")
db.disconnect()  # Might not run if error occurs
```

### 2. Use Parameterized Queries
```python
# ✅ GOOD: Safe from SQL injection
db.query("SELECT * FROM supplier WHERE name = %s", params=(user_input,))

# ❌ BAD: Vulnerable to SQL injection
db.query(f"SELECT * FROM supplier WHERE name = '{user_input}'")
```

### 3. Use Read-Only Mode for Exploratory Queries
```python
# ✅ GOOD: Safe exploration
with DBHelper(read_only=True) as db:
    result = db.query("SELECT * FROM supplier")

# ❌ BAD: Risk of accidental writes
with DBHelper() as db:
    result = db.query("SELECT * FROM supplier")
    # Might accidentally run: db.query("DELETE FROM supplier") 😱
```

### 4. Handle Exceptions Appropriately
```python
# ✅ GOOD: Specific exception handling
try:
    with DBHelper() as db:
        db.query("UPDATE invoice SET status = 'done' WHERE id = 1")
except PermissionDenied:
    print("User denied write permission")
except psycopg2.Error as e:
    print(f"Database error: {e}")

# ❌ BAD: Generic exception handling (hides issues)
try:
    with DBHelper() as db:
        db.query("UPDATE invoice SET status = 'done' WHERE id = 1")
except:
    pass  # What went wrong? We'll never know!
```

---

## Testing

### Run Unit Tests
```bash
python database_utilities/test_db_query_helper.py
```

### Test Coverage
- Query classification (READ, WRITE, SCHEMA, TRANSACTION)
- Output formatting (TABLE, JSON, CSV)
- Session management
- Permission system
- Error handling

---

## Logging

### Enable Verbose Logging

**CLI:**
```bash
python db_query_helper.py --query "SELECT * FROM supplier" --verbose
```

**Python:**
```python
db = DBHelper(verbose=True)
```

### Log Output (stderr)
```
2025-10-19 10:30:00 | INFO     | Connected to database: jitsu_dev@192.168.2.30
2025-10-19 10:30:01 | INFO     | Executing READ query: SELECT * FROM supplier LIMIT 10
2025-10-19 10:30:02 | DEBUG    | Saved session data to /tmp/db_query_session_12345.json
2025-10-19 10:30:05 | INFO     | Executing WRITE query: UPDATE invoice SET status = 'processed' WHERE id = 123
2025-10-19 10:30:05 | INFO     | WRITE operation committed
2025-10-19 10:30:10 | INFO     | Disconnected from database
```

---

## Security Considerations

### 1. Credential Storage
- Credentials stored in `.env` file (not in code)
- `.env` should be in `.gitignore`
- Never commit credentials to version control

### 2. SQL Injection Prevention
- Always use parameterized queries
- Script supports psycopg2 parameter substitution
- Never concatenate user input into SQL strings

### 3. Permission System
- READ operations: No risk, always allowed
- WRITE operations: Controlled, one approval per session
- SCHEMA operations: High risk, always require explicit approval

### 4. Audit Trail
- All queries logged to stderr
- Session statistics tracked
- Query counts by type maintained

---

## Limitations

1. **Session Tracking**: Uses process ID, so doesn't work across different processes
2. **Multi-User**: Not designed for concurrent multi-user scenarios
3. **Complex Queries**: Some complex CTEs might be misclassified as READ
4. **Stored Procedures**: CALL statements not explicitly handled (classified as READ by default)

---

## Troubleshooting

### Issue: "Could not find .env file"
**Solution:**
- Ensure `.env` exists in project root
- Or specify project path: `--project /path/to/project`

### Issue: "Missing database credentials"
**Solution:**
- Verify `.env` contains: DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT
- Check for typos in variable names

### Issue: "Database connection failed"
**Solution:**
- Verify database is running
- Check network connectivity
- Confirm credentials are correct
- Check firewall settings

### Issue: Write permission not persisting
**Solution:**
- Session file might be cleaned up between runs
- Each new process gets new session ID
- Grant permission again or modify code to use fixed session ID

---

## Future Enhancements

Potential improvements for future versions:

1. **Multi-Process Sessions**: Use database or file locking for cross-process sessions
2. **Query History**: Save query history for recall/replay
3. **Dry Run Mode**: Show what would happen without executing
4. **Query Templates**: Pre-defined safe query templates
5. **Role-Based Access**: Different permission levels for different users
6. **Query Timeout**: Configurable timeout for long-running queries
7. **Result Pagination**: Automatic pagination for large result sets
8. **Export to File**: Direct export of results to files

---

## Support

For issues, questions, or suggestions:
- Check this documentation
- Review test file: `test_db_query_helper.py`
- Examine source code: `db_query_helper.py`

---

## License

Part of the Restaurant BI project.

---

## Changelog

### Version 1.0.0 (2025-10-19)
- Initial release
- Query classification system
- Session-based permission management
- Multiple output formats
- Interactive mode
- Read-only mode
- Comprehensive error handling
- Full test suite

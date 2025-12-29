# Database Query Helper - Schema Discovery Features

## Overview
The Database Query Helper now includes powerful schema discovery features that make it easy to explore your database structure without writing SQL queries.

## Command Line Usage

### List All Tables
Display all tables in the database:
```bash
python ~/bin/claude_database_utilities/db_query_helper.py --list-tables
```

### Describe a Table
Show all columns and their properties for a specific table:
```bash
python ~/bin/claude_database_utilities/db_query_helper.py --describe-table message
```

### Search for Tables
Find tables matching a pattern (case-insensitive):
```bash
python ~/bin/claude_database_utilities/db_query_helper.py --search-tables invoice
```

### Search for Columns
Find columns across all tables matching a pattern (case-insensitive):
```bash
python ~/bin/claude_database_utilities/db_query_helper.py --search-columns sender
```

### Output Formats
All schema discovery commands support multiple output formats:
```bash
# Table format (default)
python ~/bin/claude_database_utilities/db_query_helper.py --list-tables

# JSON format
python ~/bin/claude_database_utilities/db_query_helper.py --list-tables --format json

# CSV format
python ~/bin/claude_database_utilities/db_query_helper.py --list-tables --format csv
```

## Interactive Mode Commands

Start interactive mode:
```bash
python ~/bin/claude_database_utilities/db_query_helper.py --interactive
```

### Available Interactive Commands

| Command | Description | Example |
|---------|-------------|---------|
| `.tables` | List all tables | `.tables` |
| `.tables <pattern>` | Search for tables | `.tables invoice` |
| `.describe <table>` | Show table columns | `.describe message` |
| `.search column <pattern>` | Search for columns | `.search column sender` |
| `.format [table\|json\|csv]` | Change output format | `.format json` |
| `.session` | Show session info | `.session` |
| `.help` | Show help | `.help` |
| `.exit` or `.quit` | Exit interactive mode | `.exit` |

## Python API Usage

You can also use these features programmatically:

```python
from database_utilities.db_query_helper import DBHelper

# Initialize
db = DBHelper()

# List all tables
tables = db.list_tables()
print(tables)

# Describe a table
columns = db.describe_table('message')
print(columns)

# Search for tables
invoice_tables = db.search_tables('invoice')
print(invoice_tables)

# Search for columns
sender_columns = db.search_columns('sender')
print(sender_columns)

# Search for columns in specific table pattern
columns_in_messages = db.search_columns('message', table_pattern='message')
print(columns_in_messages)

# Cleanup
db.disconnect()
```

## Context Manager Usage

```python
from database_utilities.db_query_helper import DBHelper

with DBHelper() as db:
    # List all tables
    tables = db.list_tables()

    # Describe a table
    columns = db.describe_table('message')

    # Format and display results
    print(db.format_results(tables))
    print(db.format_results(columns))
```

## Example Workflow

### Finding the Right Table and Column

1. **Search for tables** containing "message":
   ```bash
   python ~/bin/claude_database_utilities/db_query_helper.py --search-tables message
   ```
   Result: Found `message` and `message_no_raw`

2. **Describe the table** to see its structure:
   ```bash
   python ~/bin/claude_database_utilities/db_query_helper.py --describe-table message
   ```
   Result: Shows columns including `message_from`, `message_to`, `message_subject`

3. **Query the data** using the correct column names:
   ```bash
   python ~/bin/claude_database_utilities/db_query_helper.py --query "SELECT COUNT(*) FROM message WHERE message_from ILIKE '%anchor%'"
   ```

## Benefits

1. **No More Guessing**: Quickly discover table and column names without trial and error
2. **Fast Exploration**: Search across your entire database schema instantly
3. **Reduced Errors**: See exact column names, types, and constraints before writing queries
4. **Better Documentation**: Use these commands to generate database documentation
5. **Interactive Discovery**: Explore schema while working in interactive mode

## Tips

- Use `--search-tables` to find tables when you know part of the name
- Use `--describe-table` to see column details before writing queries
- Use `--search-columns` to find which tables contain a specific column
- Combine with `--format json` for easy parsing in scripts
- Use interactive mode (`.tables`, `.describe`) for rapid exploration

## See Also

- [Quick Start Guide](QUICK_START_DB_HELPER.md)
- [README](README_DB_QUERY_HELPER.md)
- [Connection Helper](README_CONNECTION_HELPER.md)

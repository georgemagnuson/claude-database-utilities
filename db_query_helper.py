#!/usr/bin/env python3
"""
Database Query Helper - Safe database access with intelligent permission system

This script provides controlled database access with automatic permission management:
- READ operations: Always allowed, no permission needed
- WRITE operations: Single permission request per session
- SCHEMA changes: Always require explicit authorization

Features:
- Automatic query classification (READ, WRITE, SCHEMA)
- Session-based permission tracking
- Multiple output formats (JSON, table, CSV)
- Transaction support
- SQL injection prevention via parameterized queries
- Comprehensive error handling and logging
- Can be used as CLI tool or imported as library

Usage:
    # CLI - Single query
    python db_query_helper.py --query "SELECT * FROM supplier LIMIT 5"

    # CLI - Interactive mode
    python db_query_helper.py --interactive

    # CLI - JSON output
    python db_query_helper.py --query "SELECT COUNT(*) FROM invoice" --format json

    # Python library
    from database_utilities.db_query_helper import DBHelper
    db = DBHelper()
    result = db.query("SELECT * FROM supplier WHERE active = true")

Author: Claude Code
Created: 2025-10-19
Version: 1.0.0
"""

import os
import sys
import re
import json
import argparse
import logging
import subprocess
import socket
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple, Union
from enum import Enum

try:
    from dotenv import load_dotenv
except ImportError:
    print("Error: python-dotenv not installed. Install with: pip install python-dotenv")
    sys.exit(1)

try:
    import psycopg2
    import psycopg2.extras
    from psycopg2 import sql
except ImportError:
    print("Error: psycopg2 not installed. Install with: pip install psycopg2-binary")
    sys.exit(1)


class QueryType(Enum):
    """Enumeration of query types with their permission requirements."""
    READ = "READ"          # SELECT, EXPLAIN - No permission needed
    WRITE = "WRITE"        # INSERT, UPDATE, DELETE - One-time session permission
    SCHEMA = "SCHEMA"      # CREATE, ALTER, DROP, TRUNCATE - Always ask
    TRANSACTION = "TRANSACTION"  # BEGIN, COMMIT, ROLLBACK - No permission needed


class OutputFormat(Enum):
    """Supported output formats."""
    TABLE = "table"
    JSON = "json"
    CSV = "csv"


class PermissionDenied(Exception):
    """Raised when user denies permission for a query."""
    pass


class DBHelper:
    """
    Database Helper with intelligent permission management.

    This class provides safe database access with automatic permission handling:
    - READ queries execute immediately
    - WRITE queries prompt once per session
    - SCHEMA changes always require explicit permission
    """

    # SQL patterns for query classification
    READ_PATTERNS = [
        r'^\s*SELECT\s',
        r'^\s*EXPLAIN\s',
        r'^\s*SHOW\s',
        r'^\s*DESCRIBE\s',
        r'^\s*WITH\s+\w+\s+AS\s*\([^)]*SELECT',  # CTE with SELECT
    ]

    WRITE_PATTERNS = [
        r'^\s*INSERT\s',
        r'^\s*UPDATE\s',
        r'^\s*DELETE\s',
        r'^\s*COPY\s',
        r'^\s*WITH\s+\w+\s+AS\s*\([^)]*(?:INSERT|UPDATE|DELETE)',  # CTE with write
    ]

    SCHEMA_PATTERNS = [
        r'^\s*CREATE\s',
        r'^\s*ALTER\s',
        r'^\s*DROP\s',
        r'^\s*TRUNCATE\s',
        r'^\s*RENAME\s',
        r'^\s*GRANT\s',
        r'^\s*REVOKE\s',
    ]

    TRANSACTION_PATTERNS = [
        r'^\s*BEGIN\s',
        r'^\s*START\s+TRANSACTION',
        r'^\s*COMMIT\s',
        r'^\s*ROLLBACK\s',
        r'^\s*SAVEPOINT\s',
    ]

    def __init__(
        self,
        project_path: Optional[str] = None,
        auto_connect: bool = True,
        verbose: bool = False,
        read_only: bool = False
    ):
        """
        Initialize the Database Helper.

        Args:
            project_path: Path to project directory (auto-detects if None)
            auto_connect: Automatically establish database connection
            verbose: Enable verbose logging
            read_only: Enable read-only mode (blocks all writes and schema changes)
        """
        self.project_path = self._find_project_path(project_path)
        self.verbose = verbose
        self.read_only = read_only
        self.connection: Optional[psycopg2.extensions.connection] = None
        self.cursor: Optional[psycopg2.extensions.cursor] = None
        self.session_id = os.getpid()
        self.session_file = Path(f"/tmp/db_query_session_{self.session_id}.json")
        self.session_data: Dict[str, Any] = {
            'session_id': self.session_id,
            'start_time': datetime.now().isoformat(),
            'write_permission_granted': False,
            'queries_executed': 0,
            'read_queries': 0,
            'write_queries': 0,
            'schema_queries': 0,
        }

        # SSH tunnel state
        self.tunnel_active = False
        self.is_remote = False
        self.ssh_config: Dict[str, str] = {}

        # Schema cache
        self.schema_cache: Optional[Dict[str, Any]] = None
        self.schema_cache_path = self.project_path / '.db_schema.json'

        # Setup logging
        log_level = logging.DEBUG if verbose else logging.WARNING
        logging.basicConfig(
            level=log_level,
            format='%(asctime)s | %(levelname)-8s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S',
            stream=sys.stderr
        )
        self.logger = logging.getLogger(__name__)

        # Load session data if exists
        self._load_session()

        # Auto-connect if requested
        if auto_connect:
            self.connect()
            # Auto-load schema cache if it exists
            self.load_schema_cache()

    def _find_project_path(self, provided_path: Optional[str]) -> Path:
        """Find the project path by looking for .env file."""
        if provided_path:
            path = Path(provided_path).resolve()
            if (path / '.env').exists():
                return path
            else:
                raise FileNotFoundError(f"No .env file found in {path}")

        # Auto-detect: look in common locations
        current_dir = Path.cwd()
        search_paths = [
            current_dir,
            current_dir.parent,
            current_dir.parent.parent,
            Path.home() / 'Documents' / 'GitHub' / 'restaurant_bi',
            Path.home() / 'Documents' / 'GitHub' / 'GMail_to_Postgres_v03',
        ]

        for path in search_paths:
            if (path / '.env').exists():
                return path

        raise FileNotFoundError("Could not find .env file. Please specify project path.")

    def _load_session(self) -> None:
        """Load session data from temporary file if it exists."""
        if self.session_file.exists():
            try:
                with open(self.session_file, 'r') as f:
                    self.session_data = json.load(f)
                self.logger.debug(f"Loaded session data from {self.session_file}")
            except Exception as e:
                self.logger.warning(f"Could not load session data: {e}")

    def _save_session(self) -> None:
        """Save session data to temporary file."""
        try:
            with open(self.session_file, 'w') as f:
                json.dump(self.session_data, f, indent=2)
            self.logger.debug(f"Saved session data to {self.session_file}")
        except Exception as e:
            self.logger.warning(f"Could not save session data: {e}")

    def connect(self) -> None:
        """Establish database connection using credentials from .env file with SSH tunnel support."""
        if self.connection is not None and not self.connection.closed:
            self.logger.debug("Already connected to database")
            return

        # Load environment variables
        env_path = self.project_path / '.env'
        if not env_path.exists():
            raise FileNotFoundError(f"Environment file not found: {env_path}")

        load_dotenv(env_path)

        # Get database credentials
        db_config = {
            'dbname': os.getenv('DB_NAME'),
            'user': os.getenv('DB_USER'),
            'password': os.getenv('DB_PASSWORD'),
            'host': os.getenv('DB_HOST'),
            'port': os.getenv('DB_PORT', '5432'),
        }

        # Validate credentials
        missing = [k for k, v in db_config.items() if not v]
        if missing:
            raise ValueError(f"Missing database credentials: {', '.join(missing)}")

        # Load SSH tunnel configuration (optional - for remote access)
        self.ssh_config = {
            'SSH_REMOTE_HOST': os.getenv('SSH_REMOTE_HOST'),
            'SSH_PORT': os.getenv('SSH_PORT'),
            'SSH_USERNAME': os.getenv('SSH_USERNAME'),
            'SSH_KEY_PATH': os.getenv('SSH_KEY_PATH'),
            'POSTGRES_JAIL_IP': os.getenv('POSTGRES_JAIL_IP'),
            'LOCAL_TUNNEL_PORT': os.getenv('LOCAL_TUNNEL_PORT'),
            'DB_PORT': db_config['port'],
        }

        # Detect if we're in remote mode (need SSH tunnel)
        self.is_remote = self._is_remote_mode(db_config['host'], int(db_config['port']))

        # Create SSH tunnel if in remote mode
        if self.is_remote:
            # Check if we have SSH config
            if not all([self.ssh_config.get('SSH_REMOTE_HOST'),
                       self.ssh_config.get('SSH_PORT'),
                       self.ssh_config.get('SSH_USERNAME'),
                       self.ssh_config.get('SSH_KEY_PATH'),
                       self.ssh_config.get('POSTGRES_JAIL_IP'),
                       self.ssh_config.get('LOCAL_TUNNEL_PORT')]):
                raise ValueError(
                    "Remote mode detected but SSH tunnel configuration is incomplete. "
                    "Required: SSH_REMOTE_HOST, SSH_PORT, SSH_USERNAME, SSH_KEY_PATH, "
                    "POSTGRES_JAIL_IP, LOCAL_TUNNEL_PORT"
                )

            if not self._create_ssh_tunnel():
                raise RuntimeError("Failed to create SSH tunnel")

            # Update connection config to use tunnel
            db_config['host'] = 'localhost'
            db_config['port'] = self.ssh_config['LOCAL_TUNNEL_PORT']
            self.logger.info(f"Using SSH tunnel: localhost:{db_config['port']}")

        try:
            self.connection = psycopg2.connect(**db_config)
            self.cursor = self.connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            mode = "via SSH tunnel" if self.is_remote else "direct"
            self.logger.info(f"Connected to database ({mode}): {db_config['dbname']}@{db_config['host']}")
        except psycopg2.Error as e:
            self.logger.error(f"Database connection failed: {e}")
            # Clean up tunnel if connection failed
            if self.is_remote:
                self._cleanup_tunnel()
            raise

    def disconnect(self) -> None:
        """Close database connection and cleanup."""
        if self.cursor:
            self.cursor.close()
        if self.connection:
            self.connection.close()
        self._cleanup_tunnel()
        self._cleanup_session()
        self.logger.info("Disconnected from database")

    def _cleanup_session(self) -> None:
        """Clean up session file."""
        if self.session_file.exists():
            try:
                self.session_file.unlink()
                self.logger.debug("Session file cleaned up")
            except Exception as e:
                self.logger.warning(f"Could not clean up session file: {e}")

    def _is_remote_mode(self, db_host: str, db_port: int) -> bool:
        """
        Detect if we're in remote mode (need SSH tunnel) or local mode.

        Args:
            db_host: Database host to test
            db_port: Database port to test

        Returns:
            True if remote (tunnel needed), False if local (direct connection works)
        """
        self.logger.debug(f"Testing direct connection to {db_host}:{db_port}")

        try:
            sock = socket.create_connection((db_host, db_port), timeout=5)
            sock.close()
            self.logger.info(f"Direct database connection available - LOCAL mode")
            return False  # Local mode, no tunnel needed

        except (socket.timeout, socket.error, OSError) as e:
            self.logger.info(f"Direct connection failed - REMOTE mode, tunnel required: {e}")
            return True  # Remote mode, tunnel needed

    def _create_ssh_tunnel(self) -> bool:
        """
        Create SSH tunnel for database access.

        Returns:
            True if tunnel created successfully, False otherwise
        """
        if not self.ssh_config:
            self.logger.error("SSH configuration not loaded")
            return False

        ssh_host = self.ssh_config.get('SSH_REMOTE_HOST')
        ssh_port = self.ssh_config.get('SSH_PORT')
        ssh_user = self.ssh_config.get('SSH_USERNAME')
        ssh_key = self.ssh_config.get('SSH_KEY_PATH')
        postgres_ip = self.ssh_config.get('POSTGRES_JAIL_IP')
        postgres_port = self.ssh_config.get('DB_PORT', '5432')
        local_port = self.ssh_config.get('LOCAL_TUNNEL_PORT')

        # Validate SSH config
        if not all([ssh_host, ssh_port, ssh_user, ssh_key, postgres_ip, local_port]):
            self.logger.error("Incomplete SSH configuration")
            return False

        # Check if SSH key exists
        if not Path(ssh_key).exists():
            self.logger.error(f"SSH key not found: {ssh_key}")
            return False

        self.logger.info(f"Creating SSH tunnel: localhost:{local_port} -> {postgres_ip}:{postgres_port}")

        # Start SSH tunnel in background
        cmd = [
            'ssh', '-i', ssh_key, '-p', ssh_port,
            '-L', f'{local_port}:{postgres_ip}:{postgres_port}',
            '-N', '-f',
            f'{ssh_user}@{ssh_host}'
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15
            )

            if result.returncode != 0:
                self.logger.error(f"Failed to start SSH tunnel (exit code: {result.returncode})")
                if result.stderr:
                    self.logger.error(f"SSH stderr: {result.stderr}")
                return False

            # Give tunnel time to establish
            self.logger.debug("Waiting for tunnel to establish...")
            time.sleep(2)

            # Test the tunnel by connecting to local port
            try:
                test_sock = socket.create_connection(('localhost', int(local_port)), timeout=5)
                test_sock.close()
                self.logger.info(f"SSH tunnel created successfully on localhost:{local_port}")
                self.tunnel_active = True
                return True

            except (socket.timeout, socket.error, OSError) as e:
                self.logger.error(f"Tunnel connection test failed: {e}")
                return False

        except subprocess.TimeoutExpired:
            self.logger.error("SSH tunnel creation timed out")
            return False
        except Exception as e:
            self.logger.error(f"SSH tunnel error: {e}")
            return False

    def _cleanup_tunnel(self) -> None:
        """Clean up any SSH tunnels we created."""
        if not self.tunnel_active or not self.ssh_config:
            return

        local_port = self.ssh_config.get('LOCAL_TUNNEL_PORT')
        postgres_ip = self.ssh_config.get('POSTGRES_JAIL_IP')

        if local_port and postgres_ip:
            self.logger.debug(f"Cleaning up SSH tunnel on port {local_port}...")
            try:
                # Kill SSH processes with our port forwarding
                subprocess.run(
                    ['pkill', '-f', f'ssh.*{local_port}.*{postgres_ip}'],
                    capture_output=True,
                    timeout=5
                )
                self.logger.info("SSH tunnel cleaned up")
                self.tunnel_active = False
            except Exception as e:
                self.logger.warning(f"Tunnel cleanup warning: {e}")

    def classify_query(self, query: str) -> QueryType:
        """
        Classify a SQL query into READ, WRITE, SCHEMA, or TRANSACTION.

        Args:
            query: SQL query string

        Returns:
            QueryType enum value
        """
        # Normalize query for pattern matching
        normalized = query.strip().upper()

        # Check transaction patterns first
        for pattern in self.TRANSACTION_PATTERNS:
            if re.match(pattern, normalized, re.IGNORECASE):
                return QueryType.TRANSACTION

        # Check schema patterns
        for pattern in self.SCHEMA_PATTERNS:
            if re.match(pattern, normalized, re.IGNORECASE):
                return QueryType.SCHEMA

        # Check write patterns
        for pattern in self.WRITE_PATTERNS:
            if re.match(pattern, normalized, re.IGNORECASE):
                return QueryType.WRITE

        # Check read patterns
        for pattern in self.READ_PATTERNS:
            if re.match(pattern, normalized, re.IGNORECASE):
                return QueryType.READ

        # Default to READ for safety (e.g., for CTEs or complex queries)
        self.logger.warning(f"Could not classify query, defaulting to READ: {query[:100]}")
        return QueryType.READ

    def _request_permission(self, query_type: QueryType, query: str) -> bool:
        """
        Request permission from user for WRITE or SCHEMA queries.

        Args:
            query_type: Type of query requiring permission
            query: The SQL query being executed

        Returns:
            True if permission granted, False otherwise
        """
        if query_type == QueryType.WRITE:
            if self.session_data['write_permission_granted']:
                # Permission already granted this session
                return True

            print("\n" + "="*70, file=sys.stderr)
            print("WRITE PERMISSION REQUEST", file=sys.stderr)
            print("="*70, file=sys.stderr)
            print(f"Query: {query[:200]}", file=sys.stderr)
            print("\nThis query will modify data in the database.", file=sys.stderr)
            print("Grant WRITE permission for this session?", file=sys.stderr)
            print("(Permission will apply to all write queries this session)", file=sys.stderr)
            print("="*70, file=sys.stderr)

            response = input("Allow write operations? [y/N]: ").strip().lower()

            if response in ['y', 'yes']:
                self.session_data['write_permission_granted'] = True
                self._save_session()
                print("✓ Write permission granted for this session\n", file=sys.stderr)
                return True
            else:
                print("✗ Write permission denied\n", file=sys.stderr)
                return False

        elif query_type == QueryType.SCHEMA:
            print("\n" + "="*70, file=sys.stderr)
            print("⚠ SCHEMA CHANGE WARNING ⚠", file=sys.stderr)
            print("="*70, file=sys.stderr)
            print(f"Query: {query}", file=sys.stderr)
            print("\n⚠ This query will modify the database schema!", file=sys.stderr)
            print("⚠ This operation can affect the structure of your database.", file=sys.stderr)
            print("="*70, file=sys.stderr)

            response = input("Execute schema change? [y/N]: ").strip().lower()

            if response in ['y', 'yes']:
                print("✓ Schema change authorized\n", file=sys.stderr)
                return True
            else:
                print("✗ Schema change denied\n", file=sys.stderr)
                return False

        return True  # READ and TRANSACTION don't need permission

    def execute(
        self,
        query: str,
        params: Optional[Union[tuple, dict]] = None,
        fetch: bool = True,
        _retry_count: int = 0
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Execute a SQL query with automatic permission handling and schema validation.

        Args:
            query: SQL query to execute
            params: Query parameters (for parameterized queries)
            fetch: Whether to fetch results (for SELECT queries)
            _retry_count: Internal retry counter for schema refresh (do not set manually)

        Returns:
            List of result rows (as dicts) if fetch=True, None otherwise

        Raises:
            PermissionDenied: If user denies permission
            psycopg2.Error: For database errors
        """
        if not self.connection or self.connection.closed:
            raise RuntimeError("Not connected to database. Call connect() first.")

        # Classify query
        query_type = self.classify_query(query)

        # Validate query against schema cache (for READ queries)
        if query_type == QueryType.READ and _retry_count == 0:
            is_valid, error_msg = self.validate_query_against_schema(query)
            if not is_valid:
                self.logger.warning(f"Schema validation failed: {error_msg}")
                print(f"⚠ Schema validation warning: {error_msg}", file=sys.stderr)
                print(f"  This may indicate the schema cache is outdated.", file=sys.stderr)

        # Check read-only mode
        if self.read_only and query_type in (QueryType.WRITE, QueryType.SCHEMA):
            raise PermissionDenied(
                f"Database helper is in read-only mode. {query_type.value} operations are not allowed."
            )

        # Request permission if needed
        if query_type in (QueryType.WRITE, QueryType.SCHEMA):
            if not self._request_permission(query_type, query):
                raise PermissionDenied(f"Permission denied for {query_type.value} operation")

        # Log query
        self.logger.info(f"Executing {query_type.value} query: {query[:100]}")

        try:
            # Execute query
            if params:
                self.cursor.execute(query, params)
            else:
                self.cursor.execute(query)

            # Update session statistics
            self.session_data['queries_executed'] += 1
            if query_type == QueryType.READ:
                self.session_data['read_queries'] += 1
            elif query_type == QueryType.WRITE:
                self.session_data['write_queries'] += 1
            elif query_type == QueryType.SCHEMA:
                self.session_data['schema_queries'] += 1
            self._save_session()

            # Fetch results if requested
            if fetch and query_type == QueryType.READ:
                results = self.cursor.fetchall()
                return [dict(row) for row in results]

            # Commit write/schema operations
            if query_type in (QueryType.WRITE, QueryType.SCHEMA):
                self.connection.commit()
                self.logger.info(f"{query_type.value} operation committed")

            # If schema was modified, refresh the cache
            if query_type == QueryType.SCHEMA and self.schema_cache:
                self.logger.info("Schema modified, refreshing cache...")
                self.refresh_schema_cache()

            return None

        except psycopg2.Error as e:
            error_str = str(e).lower()

            # Check if error is due to missing table or column (schema-related)
            schema_error_keywords = ['does not exist', 'relation', 'column', 'table', 'undefined']
            is_schema_error = any(keyword in error_str for keyword in schema_error_keywords)

            if is_schema_error and _retry_count == 0:
                self.logger.warning(f"Potential schema error detected: {e}")
                print(f"\n⚠ Query failed with potential schema error", file=sys.stderr)
                print(f"  Error: {e}", file=sys.stderr)
                print(f"  Refreshing schema cache and retrying...\n", file=sys.stderr)

                # Refresh schema cache
                self.refresh_schema_cache()

                # Retry query once
                return self.execute(query, params, fetch, _retry_count=1)

            self.logger.error(f"Query execution failed: {e}")
            if query_type in (QueryType.WRITE, QueryType.SCHEMA):
                self.connection.rollback()
                self.logger.info("Transaction rolled back")
            raise

    def query(
        self,
        query: str,
        params: Optional[Union[tuple, dict]] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Execute a query and return results (convenience method).

        Args:
            query: SQL query to execute
            params: Query parameters

        Returns:
            List of result rows (as dicts) for SELECT queries, None otherwise
        """
        query_type = self.classify_query(query)
        fetch = (query_type == QueryType.READ)
        return self.execute(query, params, fetch=fetch)

    def format_results(
        self,
        results: Optional[List[Dict[str, Any]]],
        format_type: OutputFormat = OutputFormat.TABLE
    ) -> str:
        """
        Format query results in specified format.

        Args:
            results: Query results (list of dicts)
            format_type: Output format (TABLE, JSON, or CSV)

        Returns:
            Formatted string
        """
        if results is None or len(results) == 0:
            return "No results"

        if format_type == OutputFormat.JSON:
            return json.dumps(results, indent=2, default=str)

        elif format_type == OutputFormat.CSV:
            if not results:
                return ""

            # Get column names from first row
            columns = list(results[0].keys())
            lines = [','.join(columns)]

            # Add data rows
            for row in results:
                values = [str(row.get(col, '')).replace(',', ';') for col in columns]
                lines.append(','.join(values))

            return '\n'.join(lines)

        else:  # TABLE format
            if not results:
                return "No results"

            # Get column names and calculate widths
            columns = list(results[0].keys())
            widths = {col: len(col) for col in columns}

            for row in results:
                for col in columns:
                    widths[col] = max(widths[col], len(str(row.get(col, ''))))

            # Build table
            lines = []

            # Header
            header = ' | '.join(col.ljust(widths[col]) for col in columns)
            lines.append(header)
            lines.append('-' * len(header))

            # Data rows
            for row in results:
                line = ' | '.join(str(row.get(col, '')).ljust(widths[col]) for col in columns)
                lines.append(line)

            # Footer
            lines.append('')
            lines.append(f"({len(results)} row{'s' if len(results) != 1 else ''})")

            return '\n'.join(lines)

    def get_session_info(self) -> Dict[str, Any]:
        """Get current session information."""
        return self.session_data.copy()

    def list_tables(self, schema: str = 'public') -> List[Dict[str, Any]]:
        """
        List all tables in the specified schema.

        Args:
            schema: Database schema name (default: 'public')

        Returns:
            List of table information dictionaries
        """
        query = """
            SELECT
                table_name,
                table_type
            FROM information_schema.tables
            WHERE table_schema = %s
            ORDER BY table_name
        """
        return self.query(query, (schema,))

    def describe_table(self, table_name: str, schema: str = 'public') -> List[Dict[str, Any]]:
        """
        Get column information for a specific table.

        Args:
            table_name: Name of the table
            schema: Database schema name (default: 'public')

        Returns:
            List of column information dictionaries
        """
        query = """
            SELECT
                column_name,
                data_type,
                character_maximum_length,
                is_nullable,
                column_default
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            ORDER BY ordinal_position
        """
        return self.query(query, (schema, table_name))

    def search_tables(self, pattern: str, schema: str = 'public') -> List[Dict[str, Any]]:
        """
        Search for tables matching a pattern.

        Args:
            pattern: Search pattern (case-insensitive)
            schema: Database schema name (default: 'public')

        Returns:
            List of matching table information
        """
        query = """
            SELECT
                table_name,
                table_type
            FROM information_schema.tables
            WHERE table_schema = %s
            AND table_name ILIKE %s
            ORDER BY table_name
        """
        search_pattern = f'%{pattern}%'
        return self.query(query, (schema, search_pattern))

    def search_columns(self, column_pattern: str, table_pattern: str = None, schema: str = 'public') -> List[Dict[str, Any]]:
        """
        Search for columns matching a pattern, optionally filtered by table.

        Args:
            column_pattern: Column name pattern (case-insensitive)
            table_pattern: Optional table name pattern (case-insensitive)
            schema: Database schema name (default: 'public')

        Returns:
            List of matching column information
        """
        if table_pattern:
            query = """
                SELECT
                    table_name,
                    column_name,
                    data_type,
                    is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s
                AND column_name ILIKE %s
                AND table_name ILIKE %s
                ORDER BY table_name, ordinal_position
            """
            col_search = f'%{column_pattern}%'
            tbl_search = f'%{table_pattern}%'
            return self.query(query, (schema, col_search, tbl_search))
        else:
            query = """
                SELECT
                    table_name,
                    column_name,
                    data_type,
                    is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s
                AND column_name ILIKE %s
                ORDER BY table_name, ordinal_position
            """
            col_search = f'%{column_pattern}%'
            return self.query(query, (schema, col_search))

    def generate_schema_cache(self, schema: str = 'public') -> Dict[str, Any]:
        """
        Generate complete database schema cache.

        Args:
            schema: Database schema name (default: 'public')

        Returns:
            Dictionary containing database schema information
        """
        self.logger.info("Generating database schema cache...")

        # Load environment to get DB details
        env_path = self.project_path / '.env'
        load_dotenv(env_path)

        cache = {
            'database': os.getenv('DB_NAME'),
            'host': os.getenv('DB_HOST'),
            'schema': schema,
            'last_updated': datetime.now().isoformat(),
            'tables': {}
        }

        # Get all tables
        tables_query = """
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = %s
            ORDER BY table_name
        """
        tables = self.query(tables_query, (schema,))

        if not tables:
            self.logger.warning(f"No tables found in schema '{schema}'")
            return cache

        # For each table, get columns with detailed information
        for table_info in tables:
            table_name = table_info['table_name']

            columns_query = """
                SELECT
                    c.column_name,
                    c.data_type,
                    c.character_maximum_length,
                    c.is_nullable,
                    c.column_default,
                    CASE
                        WHEN pk.column_name IS NOT NULL THEN 'PRI'
                        WHEN fk.column_name IS NOT NULL THEN 'FOR'
                        ELSE NULL
                    END as key_type
                FROM information_schema.columns c
                LEFT JOIN (
                    SELECT ku.column_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage ku
                        ON tc.constraint_name = ku.constraint_name
                        AND tc.table_schema = ku.table_schema
                    WHERE tc.constraint_type = 'PRIMARY KEY'
                        AND tc.table_schema = %s
                        AND tc.table_name = %s
                ) pk ON c.column_name = pk.column_name
                LEFT JOIN (
                    SELECT ku.column_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage ku
                        ON tc.constraint_name = ku.constraint_name
                        AND tc.table_schema = ku.table_schema
                    WHERE tc.constraint_type = 'FOREIGN KEY'
                        AND tc.table_schema = %s
                        AND tc.table_name = %s
                ) fk ON c.column_name = fk.column_name
                WHERE c.table_schema = %s AND c.table_name = %s
                ORDER BY c.ordinal_position
            """

            columns = self.query(columns_query, (schema, table_name, schema, table_name, schema, table_name))

            # Format column information
            formatted_columns = []
            for col in columns:
                col_info = {
                    'name': col['column_name'],
                    'type': col['data_type'],
                    'nullable': col['is_nullable'] == 'YES'
                }

                # Add length if applicable
                if col['character_maximum_length']:
                    col_info['type'] = f"{col['data_type']}({col['character_maximum_length']})"

                # Add key information
                if col['key_type']:
                    col_info['key'] = col['key_type']

                # Add default if present
                if col['column_default']:
                    col_info['default'] = col['column_default']

                formatted_columns.append(col_info)

            cache['tables'][table_name] = {
                'type': table_info['table_type'],
                'columns': formatted_columns
            }

        self.logger.info(f"Schema cache generated: {len(cache['tables'])} tables")
        return cache

    def save_schema_cache(self, cache: Optional[Dict[str, Any]] = None) -> None:
        """
        Save schema cache to .db_schema.json file in project root.

        Args:
            cache: Schema cache to save (generates new if None)
        """
        if cache is None:
            cache = self.generate_schema_cache()

        try:
            with open(self.schema_cache_path, 'w') as f:
                json.dump(cache, f, indent=2)

            self.schema_cache = cache
            self.logger.info(f"Schema cache saved to: {self.schema_cache_path}")
            print(f"✓ Schema cache saved: {self.schema_cache_path}", file=sys.stderr)
            print(f"  Database: {cache['database']}", file=sys.stderr)
            print(f"  Tables: {len(cache['tables'])}", file=sys.stderr)
            print(f"  Last updated: {cache['last_updated']}", file=sys.stderr)

        except Exception as e:
            self.logger.error(f"Failed to save schema cache: {e}")
            raise

    def load_schema_cache(self) -> bool:
        """
        Load schema cache from .db_schema.json file if it exists.

        Returns:
            True if cache loaded successfully, False otherwise
        """
        if not self.schema_cache_path.exists():
            self.logger.debug(f"No schema cache found at {self.schema_cache_path}")
            return False

        try:
            with open(self.schema_cache_path, 'r') as f:
                self.schema_cache = json.load(f)

            self.logger.info(f"Schema cache loaded: {len(self.schema_cache.get('tables', {}))} tables")
            return True

        except Exception as e:
            self.logger.warning(f"Failed to load schema cache: {e}")
            return False

    def refresh_schema_cache(self) -> None:
        """Refresh schema cache by regenerating from database."""
        self.logger.info("Refreshing schema cache...")
        self.save_schema_cache()

    def validate_query_against_schema(self, query: str) -> Tuple[bool, Optional[str]]:
        """
        Validate query against schema cache for table/column existence.

        Args:
            query: SQL query to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not self.schema_cache:
            # No schema cache available, skip validation
            return (True, None)

        # Extract table names from query (simple regex-based extraction)
        # This catches common patterns like FROM table, JOIN table, UPDATE table, etc.
        table_pattern = r'\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+([a-zA-Z_][a-zA-Z0-9_]*)'
        tables_in_query = set(re.findall(table_pattern, query, re.IGNORECASE))

        # Check if tables exist in schema
        available_tables = set(self.schema_cache.get('tables', {}).keys())
        missing_tables = tables_in_query - available_tables

        if missing_tables:
            return (False, f"Table(s) not found in schema: {', '.join(missing_tables)}")

        return (True, None)

    def __enter__(self):
        """Context manager entry."""
        if not self.connection or self.connection.closed:
            self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.disconnect()
        return False


def interactive_mode(db: DBHelper, output_format: OutputFormat = OutputFormat.TABLE):
    """
    Run database helper in interactive mode.

    Args:
        db: DBHelper instance
        output_format: Default output format
    """
    print("\n" + "="*70)
    print("DATABASE QUERY HELPER - INTERACTIVE MODE")
    print("="*70)
    print("Commands:")
    print("  .exit, .quit, exit, quit  - Exit interactive mode")
    print("  .format [table|json|csv]  - Change output format")
    print("  .session                  - Show session information")
    print("  .tables [pattern]         - List tables (optional pattern search)")
    print("  .describe <table>         - Show table columns")
    print("  .search column <pattern>  - Search for columns by name")
    print("  .help                     - Show this help")
    print("="*70)
    print()

    current_format = output_format

    while True:
        try:
            # Get query from user
            query = input("SQL> ").strip()

            if not query:
                continue

            # Handle commands
            if query.lower() in ['.exit', '.quit', 'exit', 'quit']:
                print("Goodbye!")
                break

            elif query.lower() == '.help':
                print("\nCommands:")
                print("  .exit, .quit              - Exit")
                print("  .format [table|json|csv]  - Change output format")
                print("  .session                  - Show session info")
                print("  .tables [pattern]         - List tables (optional pattern)")
                print("  .describe <table>         - Show table columns")
                print("  .search column <pattern>  - Search for columns by name")
                print("  .help                     - Show this help\n")
                continue

            elif query.lower().startswith('.format'):
                parts = query.split()
                if len(parts) == 2:
                    fmt = parts[1].lower()
                    if fmt in ['table', 'json', 'csv']:
                        current_format = OutputFormat(fmt)
                        print(f"Output format set to: {current_format.value}")
                    else:
                        print("Invalid format. Use: table, json, or csv")
                else:
                    print(f"Current format: {current_format.value}")
                continue

            elif query.lower() == '.session':
                session_info = db.get_session_info()
                print("\nSession Information:")
                print(f"  Session ID: {session_info['session_id']}")
                print(f"  Start Time: {session_info['start_time']}")
                print(f"  Write Permission: {'Granted' if session_info['write_permission_granted'] else 'Not granted'}")
                print(f"  Queries Executed: {session_info['queries_executed']}")
                print(f"    - Read: {session_info['read_queries']}")
                print(f"    - Write: {session_info['write_queries']}")
                print(f"    - Schema: {session_info['schema_queries']}")
                print()
                continue

            elif query.lower().startswith('.tables'):
                parts = query.split(maxsplit=1)
                if len(parts) == 2:
                    # Search for tables matching pattern
                    pattern = parts[1].strip()
                    results = db.search_tables(pattern)
                    if results:
                        print(f"\nTables matching '{pattern}':")
                    else:
                        print(f"\nNo tables found matching '{pattern}'")
                else:
                    # List all tables
                    results = db.list_tables()
                    print("\nAvailable Tables:")
                output = db.format_results(results, current_format)
                print(output)
                print()
                continue

            elif query.lower().startswith('.describe'):
                parts = query.split(maxsplit=1)
                if len(parts) == 2:
                    table_name = parts[1].strip()
                    results = db.describe_table(table_name)
                    if results:
                        print(f"\nColumns in table '{table_name}':")
                        output = db.format_results(results, current_format)
                        print(output)
                    else:
                        print(f"\nTable '{table_name}' not found or has no columns")
                else:
                    print("Usage: .describe <table_name>")
                print()
                continue

            elif query.lower().startswith('.search'):
                parts = query.split()
                if len(parts) >= 3 and parts[1].lower() == 'column':
                    column_pattern = ' '.join(parts[2:])
                    results = db.search_columns(column_pattern)
                    if results:
                        print(f"\nColumns matching '{column_pattern}':")
                        output = db.format_results(results, current_format)
                        print(output)
                    else:
                        print(f"\nNo columns found matching '{column_pattern}'")
                else:
                    print("Usage: .search column <pattern>")
                print()
                continue

            # Execute query
            results = db.query(query)

            # Display results
            output = db.format_results(results, current_format)
            print(output)
            print()

        except PermissionDenied as e:
            print(f"Permission denied: {e}\n", file=sys.stderr)
        except psycopg2.Error as e:
            print(f"Database error: {e}\n", file=sys.stderr)
        except KeyboardInterrupt:
            print("\n\nInterrupted. Type .exit to quit.\n")
        except Exception as e:
            print(f"Error: {e}\n", file=sys.stderr)


def main():
    """Main entry point for CLI usage."""
    parser = argparse.ArgumentParser(
        description='Database Query Helper - Safe database access with intelligent permissions',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all tables
  python db_query_helper.py --list-tables

  # Describe a table
  python db_query_helper.py --describe-table message

  # Search for tables
  python db_query_helper.py --search-tables invoice

  # Search for columns
  python db_query_helper.py --search-columns sender

  # Single query
  python db_query_helper.py --query "SELECT COUNT(*) FROM supplier"

  # Interactive mode
  python db_query_helper.py --interactive

  # JSON output
  python db_query_helper.py --query "SELECT * FROM invoice LIMIT 5" --format json

  # Read-only mode
  python db_query_helper.py --interactive --read-only

  # Verbose logging
  python db_query_helper.py --query "SELECT version()" --verbose
"""
    )

    parser.add_argument(
        '--query', '-q',
        type=str,
        help='SQL query to execute'
    )
    parser.add_argument(
        '--interactive', '-i',
        action='store_true',
        help='Start interactive mode'
    )
    parser.add_argument(
        '--list-tables', '-l',
        action='store_true',
        help='List all tables in the database'
    )
    parser.add_argument(
        '--describe-table', '-d',
        type=str,
        metavar='TABLE',
        help='Show columns for specified table'
    )
    parser.add_argument(
        '--search-tables',
        type=str,
        metavar='PATTERN',
        help='Search for tables matching pattern'
    )
    parser.add_argument(
        '--search-columns',
        type=str,
        metavar='PATTERN',
        help='Search for columns matching pattern'
    )
    parser.add_argument(
        '--refresh-schema',
        action='store_true',
        help='Refresh database schema cache (.db_schema.json)'
    )
    parser.add_argument(
        '--format', '-f',
        type=str,
        choices=['table', 'json', 'csv'],
        default='table',
        help='Output format (default: table)'
    )
    parser.add_argument(
        '--project',
        type=str,
        help='Project directory path (auto-detects if not provided)'
    )
    parser.add_argument(
        '--read-only',
        action='store_true',
        help='Enable read-only mode (blocks all writes and schema changes)'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose logging'
    )

    args = parser.parse_args()

    # Validate arguments - need at least one action
    actions = [
        args.query,
        args.interactive,
        args.list_tables,
        args.describe_table,
        args.search_tables,
        args.search_columns,
        args.refresh_schema
    ]
    if not any(actions):
        parser.print_help()
        print("\nError: At least one action is required (--query, --interactive, --list-tables, etc.)", file=sys.stderr)
        sys.exit(1)

    # Create database helper
    try:
        db = DBHelper(
            project_path=args.project,
            verbose=args.verbose,
            read_only=args.read_only
        )
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    # Determine output format
    output_format = OutputFormat(args.format)

    try:
        if args.refresh_schema:
            # Refresh schema cache
            db.refresh_schema_cache()
        elif args.interactive:
            # Interactive mode
            interactive_mode(db, output_format)
        elif args.list_tables:
            # List all tables
            results = db.list_tables()
            output = db.format_results(results, output_format)
            print(output)
        elif args.describe_table:
            # Describe table columns
            results = db.describe_table(args.describe_table)
            if results:
                output = db.format_results(results, output_format)
                print(output)
            else:
                print(f"Table '{args.describe_table}' not found", file=sys.stderr)
                sys.exit(1)
        elif args.search_tables:
            # Search for tables
            results = db.search_tables(args.search_tables)
            if results:
                output = db.format_results(results, output_format)
                print(output)
            else:
                print(f"No tables found matching '{args.search_tables}'", file=sys.stderr)
        elif args.search_columns:
            # Search for columns
            results = db.search_columns(args.search_columns)
            if results:
                output = db.format_results(results, output_format)
                print(output)
            else:
                print(f"No columns found matching '{args.search_columns}'", file=sys.stderr)
        else:
            # Single query mode
            results = db.query(args.query)
            output = db.format_results(results, output_format)
            print(output)

    except PermissionDenied as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except psycopg2.Error as e:
        print(f"Database error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        db.disconnect()


if __name__ == "__main__":
    main()

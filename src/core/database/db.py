import sqlite3
import os
import json
from typing import List, Dict, Any, Optional, Tuple
from src.core.config.config import settings
from src.core.logging.logger import logger

class DatabaseManager:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or str(settings.AIOS_DB_PATH)
        
        # Ensure directories exist
        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
            
        self.initialize_schema()

    def get_connection(self) -> sqlite3.Connection:
        """Create a connection with WAL mode and foreign keys enabled."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode for concurrent reads/writes safety
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def initialize_schema(self) -> None:
        """Create database tables if they do not exist."""
        with self.get_connection() as conn:
            # Plans table
            conn.execute("""
            CREATE TABLE IF NOT EXISTS plans (
                plan_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                objective TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                completed_at REAL,
                failure_info TEXT,
                plan_hash TEXT
            )
            """)
            try:
                conn.execute("ALTER TABLE plans ADD COLUMN plan_hash TEXT;")
            except Exception:
                pass

            # Plan steps table
            conn.execute("""
            CREATE TABLE IF NOT EXISTS plan_steps (
                plan_id TEXT NOT NULL,
                step_id TEXT NOT NULL,
                execution_id TEXT,
                sequence INTEGER NOT NULL,
                description TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                arguments TEXT NOT NULL, -- JSON string
                status TEXT NOT NULL,
                result TEXT, -- JSON string
                error TEXT,
                error_category TEXT,
                PRIMARY KEY (plan_id, step_id),
                FOREIGN KEY (plan_id) REFERENCES plans (plan_id) ON DELETE CASCADE
            )
            """)

            # Executions table for idempotency
            conn.execute("""
            CREATE TABLE IF NOT EXISTS executions (
                execution_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                step_id TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at REAL NOT NULL,
                completed_at REAL,
                result TEXT -- JSON string result of ToolResult
            )
            """)

            # Events table (Append-only logs)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                request_id TEXT,
                plan_id TEXT,
                step_id TEXT,
                execution_id TEXT,
                event_type TEXT NOT NULL,
                timestamp REAL NOT NULL,
                sanitized_metadata TEXT -- JSON string
            )
            """)

            # Memory items table
            conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_items (
                memory_id TEXT PRIMARY KEY,
                memory_type TEXT NOT NULL,
                content TEXT NOT NULL,
                source TEXT NOT NULL,
                importance INTEGER NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                last_accessed_at REAL NOT NULL,
                metadata TEXT -- JSON string
            )
            """)

            # Workflows table
            conn.execute("""
            CREATE TABLE IF NOT EXISTS workflows (
                workflow_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                objective TEXT NOT NULL,
                selected_agents TEXT NOT NULL,
                agent_proposals TEXT,
                merged_proposal TEXT,
                plan_id TEXT,
                status TEXT NOT NULL,
                current_stage TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                completed_at REAL,
                failure_info TEXT
            )
            """)

            # Tasks table
            conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                query TEXT NOT NULL,
                intent_type TEXT NOT NULL,
                selected_agents TEXT, -- JSON array
                plan_id TEXT,
                risk_level TEXT NOT NULL,
                status TEXT NOT NULL,
                approval_status TEXT NOT NULL,
                execution_progress REAL DEFAULT 0.0,
                verification_result TEXT, -- JSON object
                final_result TEXT, -- JSON object
                failure_info TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                completed_at REAL
            )
            """)

            # User preferences table
            conn.execute("""
            CREATE TABLE IF NOT EXISTS user_preferences (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """)
            conn.commit()
        logger.info(f"SQLite Schema initialized at: {self.db_path}")

    def execute_write(self, query: str, params: Tuple[Any, ...] = ()) -> int:
        """Execute a mutating query (INSERT/UPDATE/DELETE). Returns number of affected rows."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            conn.commit()
            return cursor.rowcount

    def execute_read(self, query: str, params: Tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        """Execute a read query. Returns list of rows as dictionaries."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            return [dict(r) for r in rows]
            
    def execute_read_one(self, query: str, params: Tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        """Execute a read query expecting at most one row."""
        rows = self.execute_read(query, params)
        return rows[0] if rows else None

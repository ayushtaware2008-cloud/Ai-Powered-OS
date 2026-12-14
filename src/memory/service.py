import time
import uuid
import re
import json
from typing import List, Dict, Any, Optional
from src.core.database.db import DatabaseManager
from src.core.exceptions.base import AIOSBaseException
from src.core.logging.logger import logger

class SensitiveDataException(AIOSBaseException):
    """Raised when memory content contains sensitive credentials/secrets."""
    pass

class MemoryService:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    def has_sensitive_data(self, content: str) -> bool:
        """Check for passwords, API keys, auth tokens, or private secrets in text."""
        content_lower = content.lower()
        sensitive_keywords = ["api_key", "apikey", "password", "passwd", "secret", "private_key", "auth_token", "bearer", "token"]
        
        for kw in sensitive_keywords:
            if kw in content_lower:
                # Matches: key: val, key = val, key is val, key is: val
                if re.search(rf"{kw}\s*(?:is\s*)?[:=]\s*", content_lower):
                    return True
                    
        # Match high-entropy strings (e.g. alphanumeric/dashed length 32+)
        import string
        words = content.split()
        for w in words:
            w_clean = w.strip(string.punctuation)
            w_check = w_clean.replace("-", "").replace("_", "")
            if len(w_clean) >= 32 and w_check.isalnum() and not w_check.isdigit() and not w_check.isalpha():
                return True
        return False

    def create_memory(
        self,
        memory_type: str,
        content: str,
        source: str,
        importance: int = 1,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Create a new memory item after validating for credentials."""
        # 1. Validation
        valid_types = {"USER_PREFERENCE", "PROJECT_CONTEXT", "TASK_HISTORY", "FACT", "SESSION_CONTEXT", "SYSTEM_METADATA"}
        if memory_type not in valid_types:
            raise ValueError(f"Invalid memory type: {memory_type}")
            
        valid_sources = {"USER_CONFIRMED", "USER_PROVIDED", "SYSTEM_DERIVED", "LLM_DERIVED", "TOOL_DERIVED"}
        if source not in valid_sources:
            raise ValueError(f"Invalid memory source: {source}")

        # 2. Sensitive Data Filtering
        if self.has_sensitive_data(content):
            raise SensitiveDataException("Memory storage rejected: Sensitive credentials or secrets detected.")

        memory_id = f"MEM-{uuid.uuid4().hex[:8].upper()}"
        now = time.time()
        metadata_str = json.dumps(metadata or {})

        self.db.execute_write(
            """
            INSERT INTO memory_items (memory_id, memory_type, content, source, importance, created_at, updated_at, last_accessed_at, metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (memory_id, memory_type, content, source, importance, now, now, now, metadata_str)
        )
        
        # Log event persistent
        self.log_event("MEMORY_CREATED", plan_id=None, step_id=None, execution_id=None, metadata={"memory_id": memory_id, "type": memory_type})
        
        return {
            "memory_id": memory_id,
            "memory_type": memory_type,
            "content": content,
            "source": source,
            "importance": importance,
            "created_at": now,
            "updated_at": now,
            "last_accessed_at": now,
            "metadata": metadata or {}
        }

    def get_memory(self, memory_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a specific memory item, updating its last_accessed_at timestamp."""
        now = time.time()
        self.db.execute_write(
            "UPDATE memory_items SET last_accessed_at = ? WHERE memory_id = ?",
            (now, memory_id)
        )
        row = self.db.execute_read_one(
            "SELECT * FROM memory_items WHERE memory_id = ?",
            (memory_id,)
        )
        if not row:
            return None
            
        self.log_event("MEMORY_ACCESSED", plan_id=None, step_id=None, execution_id=None, metadata={"memory_id": memory_id})
        
        # Parse metadata
        meta = {}
        if row["metadata"]:
            try:
                meta = json.loads(row["metadata"])
            except Exception:
                pass
        
        return {
            "memory_id": row["memory_id"],
            "memory_type": row["memory_type"],
            "content": row["content"],
            "source": row["source"],
            "importance": row["importance"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_accessed_at": now,
            "metadata": meta
        }

    def update_memory(self, memory_id: str, content: str, importance: int = 1, metadata: Optional[Dict[str, Any]] = None) -> None:
        """Update an existing memory item."""
        if self.has_sensitive_data(content):
            raise SensitiveDataException("Memory update rejected: Sensitive credentials or secrets detected.")
            
        now = time.time()
        metadata_str = json.dumps(metadata or {})
        
        rows_affected = self.db.execute_write(
            """
            UPDATE memory_items 
            SET content = ?, importance = ?, updated_at = ?, last_accessed_at = ?, metadata = ?
            WHERE memory_id = ?
            """,
            (content, importance, now, now, metadata_str, memory_id)
        )
        if rows_affected == 0:
            raise KeyError(f"Memory item '{memory_id}' not found.")
            
        self.log_event("MEMORY_UPDATED", plan_id=None, step_id=None, execution_id=None, metadata={"memory_id": memory_id})

    def delete_memory(self, memory_id: str) -> None:
        """Delete a memory item."""
        rows_affected = self.db.execute_write(
            "DELETE FROM memory_items WHERE memory_id = ?",
            (memory_id,)
        )
        if rows_affected == 0:
            raise KeyError(f"Memory item '{memory_id}' not found.")
            
        self.log_event("MEMORY_DELETED", plan_id=None, step_id=None, execution_id=None, metadata={"memory_id": memory_id})

    def search_memory(
        self,
        query: str = "",
        memory_type: Optional[str] = None,
        source: Optional[str] = None,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Filter memory items using simple deterministic query matching."""
        sql = "SELECT * FROM memory_items WHERE 1=1"
        params: List[Any] = []
        
        if query:
            sql += " AND content LIKE ?"
            params.append(f"%{query}%")
            
        if memory_type:
            sql += " AND memory_type = ?"
            params.append(memory_type)
            
        if source:
            sql += " AND source = ?"
            params.append(source)
            
        sql += " ORDER BY importance DESC, last_accessed_at DESC LIMIT ?"
        params.append(limit)
        
        rows = self.db.execute_read(sql, tuple(params))
        
        results = []
        for r in rows:
            meta = {}
            if r["metadata"]:
                try:
                    meta = json.loads(r["metadata"])
                except Exception:
                    pass
            results.append({
                "memory_id": r["memory_id"],
                "memory_type": r["memory_type"],
                "content": r["content"],
                "source": r["source"],
                "importance": r["importance"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "last_accessed_at": r["last_accessed_at"],
                "metadata": meta
            })
        return results

    def log_event(
        self,
        event_type: str,
        request_id: Optional[str] = None,
        plan_id: Optional[str] = None,
        step_id: Optional[str] = None,
        execution_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Helper to append an entry to the append-only events database."""
        event_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
        now = time.time()
        metadata_str = json.dumps(metadata or {})
        
        self.db.execute_write(
            """
            INSERT INTO events (event_id, request_id, plan_id, step_id, execution_id, event_type, timestamp, sanitized_metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, request_id, plan_id, step_id, execution_id, event_type, now, metadata_str)
        )

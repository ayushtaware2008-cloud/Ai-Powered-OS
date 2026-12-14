import pytest
from unittest.mock import MagicMock, patch
from src.core.config.config import settings
from src.core.database.db import DatabaseManager
from src.memory.service import MemoryService, SensitiveDataException
from src.memory.context import ContextService
from src.tools.registry import ToolRegistry
from src.tools.filesystem import CreateDirectoryTool
from src.security.models import RiskLevel, PermissionType, PermissionPolicy
from src.security.engine import SecurityEngine
from src.ai.llm.mock import MockLLMClient
from src.intent.engine import IntentEngine
from src.intent.router import UnifiedIntentRouter
from src.intent.models import IntentType

@pytest.fixture
def memory_env(tmp_path):
    old_workspace = settings.APPROVED_WORKSPACE_DIR
    settings.APPROVED_WORKSPACE_DIR = tmp_path

    db = DatabaseManager()
    db.execute_write("DELETE FROM memory_items")
    db.execute_write("DELETE FROM events")
    db.execute_write("DELETE FROM plans")
    db.execute_write("DELETE FROM plan_steps")

    memory_service = MemoryService(db)
    context_service = ContextService(memory_service)

    policy = PermissionPolicy(
        allowed_permissions=[PermissionType.FILESYSTEM_READ, PermissionType.FILESYSTEM_WRITE],
        max_allowed_risk=RiskLevel.MEDIUM
    )
    sec_engine = SecurityEngine(policy, db)
    registry = ToolRegistry(sec_engine)
    mock_llm = MockLLMClient()
    intent_engine = IntentEngine(mock_llm, registry)

    yield {
        "db": db,
        "memory_service": memory_service,
        "context_service": context_service,
        "intent_engine": intent_engine,
        "mock_llm": mock_llm,
        "registry": registry
    }

    settings.APPROVED_WORKSPACE_DIR = old_workspace

# ==============================================================================
# Memory & Context Injection Tests
# ==============================================================================

def test_relevant_memory_retrieval_and_ranking(memory_env):
    mem = memory_env["memory_service"]
    ctx = memory_env["context_service"]

    # Store general and specific memory items
    mem.create_memory("PROJECT_CONTEXT", "Project name is AlphaEngine", source="USER_PROVIDED", importance=5)
    mem.create_memory("FACT", "Workspace initialized on Windows 11", source="SYSTEM_DERIVED", importance=2)
    mem.create_memory("USER_PREFERENCE", "User prefers TypeScript for frontends", source="USER_PROVIDED", importance=1)

    # Search for project context
    context_str = ctx.build_context("What is AlphaEngine?")
    assert "AlphaEngine" in context_str
    assert "PROJECT_CONTEXT" in context_str

def test_context_budget_item_and_char_limits(memory_env):
    mem = memory_env["memory_service"]
    ctx = memory_env["context_service"]

    # Insert 25 memories (budget limit is 10)
    for i in range(25):
        mem.create_memory("FACT", f"Memory item #{i} content snippet", source="SYSTEM_DERIVED", importance=1)

    context_str = ctx.build_context("Show memories")
    
    # Should contain at most CONTEXT_BUDGET_ITEMS (10)
    block_count = context_str.count("=== CONTEXT DATA BLOCK")
    assert block_count <= settings.CONTEXT_BUDGET_ITEMS
    assert len(context_str) <= settings.CONTEXT_BUDGET_CHARS

def test_sensitive_data_exclusion_from_context(memory_env):
    mem = memory_env["memory_service"]
    ctx = memory_env["context_service"]

    # Trying to create memory with sensitive key must fail
    with pytest.raises(SensitiveDataException):
        mem.create_memory("FACT", "The secret api_key: sk-1234567890abcdef1234567890abcdef", source="USER_PROVIDED")

    # If sensitive data somehow made it into DB, context builder filters it
    db = memory_env["db"]
    db.execute_write(
        """
        INSERT INTO memory_items (memory_id, memory_type, content, source, importance, created_at, updated_at, last_accessed_at, metadata)
        VALUES ('MEM-LEAK', 'FACT', 'bearer: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.evil', 'TOOL_DERIVED', 5, 100, 100, 100, '{}')
        """
    )
    
    context_str = ctx.build_context("Get tokens")
    assert "bearer" not in context_str
    assert "MEM-LEAK" not in context_str

def test_conversational_follow_up_memory(memory_env):
    ctx = memory_env["context_service"]

    # Turn 1: First query
    ctx.record_interaction("Create a python web project", "Created project directory Structure in workspace.")

    # Turn 2: Follow-up query
    ctx_str = ctx.build_context("Add a README too")
    assert "python web project" in ctx_str
    assert "Created project directory" in ctx_str

def test_graceful_handling_when_memory_fails(memory_env):
    ctx = memory_env["context_service"]
    
    with patch.object(ctx.memory, "search_memory", side_effect=Exception("Database lock error")):
        # Must not raise exception, return empty context string gracefully
        result = ctx.build_context("Any query")
        assert result == ""

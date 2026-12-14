import re
from typing import List, Dict, Any, Optional
from src.core.config.config import settings
from src.core.logging.logger import logger
from src.memory.service import MemoryService, SensitiveDataException

class ContextService:
    def __init__(self, memory_service: MemoryService):
        self.memory = memory_service

    def build_context(self, user_query: str, project_id: Optional[str] = None) -> str:
        """Query relevant memories, rank them, and assemble a bounded context string for the LLM."""
        try:
            # 1. Fetch recent memory items (general context / session history)
            memories = self.memory.search_memory(
                query="",
                limit=settings.CONTEXT_BUDGET_ITEMS
            )
            
            # 2. Extract significant keywords from user query to pull specific matching memories
            # Clean words and filter out stopwords
            stop_words = {"what", "how", "much", "show", "tell", "about", "with", "this", "that", "from", "the", "and", "for", "are", "you"}
            words = re.findall(r'\b[a-zA-Z0-9_\-\.]{3,}\b', user_query.lower())
            query_keywords = [w for w in words if w not in stop_words][:4]

            for word in query_keywords:
                try:
                    matched = self.memory.search_memory(query=word, limit=3)
                    for m in matched:
                        if not any(existing["memory_id"] == m["memory_id"] for existing in memories):
                            memories.append(m)
                except Exception as ex:
                    logger.warning(f"Context keyword search failed for '{word}': {str(ex)}")

            # 3. Rank memories: Prioritize by importance, then by recency (last_accessed_at / created_at)
            memories.sort(
                key=lambda item: (item.get("importance", 1), item.get("last_accessed_at", 0)),
                reverse=True
            )

            # Truncate to maximum allowed items budget
            memories = memories[:settings.CONTEXT_BUDGET_ITEMS]

            # 4. Format bounded context blocks, clearly separating instructions from untrusted data
            context_blocks = []
            current_len = 0
            
            for idx, item in enumerate(memories):
                # Ensure no secrets leak in context
                content = str(item.get("content", ""))
                if self.memory.has_sensitive_data(content):
                    continue
                    
                block = (
                    f"=== CONTEXT DATA BLOCK {idx+1} (Source: {item.get('source', 'UNKNOWN')}) ===\n"
                    f"Type: {item.get('memory_type', 'FACT')}\n"
                    f"Content: {content}\n"
                    f"================================================\n"
                )
                
                # Check character length limits
                if current_len + len(block) > settings.CONTEXT_BUDGET_CHARS:
                    break
                    
                context_blocks.append(block)
                current_len += len(block)
                
                # Update last accessed time for metrics
                try:
                    self.memory.get_memory(item["memory_id"])
                except Exception:
                    pass

            return "\n".join(context_blocks)
        except Exception as e:
            logger.warning(f"Failed to build memory context: {str(e)}. Proceeding without context.")
            return ""

    def record_interaction(
        self,
        user_query: str,
        response_summary: str,
        memory_type: str = "SESSION_CONTEXT",
        importance: int = 1,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """Record a conversation turn or task result into memory safely."""
        try:
            content = f"User asked: {user_query} | AIOS result: {response_summary}"
            # Check for sensitive data before creating
            if not self.memory.has_sensitive_data(content):
                return self.memory.create_memory(
                    memory_type=memory_type,
                    content=content,
                    source="SYSTEM_DERIVED",
                    importance=importance,
                    metadata=metadata
                )
        except Exception as e:
            logger.warning(f"Could not persist interaction to memory: {str(e)}")
        return None


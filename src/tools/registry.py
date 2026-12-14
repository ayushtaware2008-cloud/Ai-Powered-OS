import time
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, ValidationError
from src.core.exceptions.base import (
    PermissionDeniedException,
    InvalidPathException,
    ToolExecutionException,
    SecurityException
)
from src.core.logging.logger import logger
from src.security.engine import SecurityEngine
from src.security.audit import AuditLogEntry
from src.security.models import RiskLevel
from src.tools.base import BaseTool, ToolRequest, ToolResult, ToolDefinition

class ToolRegistry:
    def __init__(self, security_engine: SecurityEngine):
        self.security_engine = security_engine
        self._tools: Dict[str, BaseTool] = {}
        self._idempotency_cache: Dict[str, ToolResult] = {}

    def register_tool(self, tool: BaseTool) -> None:
        """Register a new tool instance in the registry."""
        if tool.name in self._tools:
            raise ValueError(f"Tool with name '{tool.name}' is already registered.")
        self._tools[tool.name] = tool
        logger.info(f"Registered tool: {tool.name} (Risk: {tool.risk_level.value})")

    def has_tool(self, name: str) -> bool:
        """Check if a tool is registered."""
        return name in self._tools

    def get_tool(self, name: str) -> BaseTool:
        """Retrieve a tool by name."""
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found in registry.")
        return self._tools[name]

    def list_tools(self) -> List[ToolDefinition]:
        """List all available tools and their definitions."""
        return [tool.get_definition() for tool in self._tools.values()]

    def execute_request(self, request: ToolRequest) -> ToolResult:
        """Execute a tool via a controlled ToolRequest wrapper, validating all inputs and security bounds."""
        name = request.tool_name
        arguments = request.arguments
        req_id = request.request_id
        
        start_time = time.perf_counter()
        
        # Check tool exists
        if name not in self._tools:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            AuditLogEntry.log(
                request_id=req_id,
                tool_name=name,
                risk_level=RiskLevel.LOW,
                success=False,
                duration_ms=duration_ms,
                arguments=arguments,
                error_category="NOT_FOUND",
                error_message=f"Tool '{name}' not found."
            )
            return ToolResult(
                success=False,
                error=f"Tool '{name}' not found.",
                error_category="NOT_FOUND",
                execution_duration_ms=duration_ms,
                request_id=req_id,
                step_id=request.step_id,
                execution_id=request.execution_id
            )

        tool = self._tools[name]

        # Idempotency Cache Check (Mutating tools only)
        if request.execution_id and not tool.read_only:
            exec_row = self.security_engine.db.execute_read_one(
                "SELECT * FROM executions WHERE execution_id = ?",
                (request.execution_id,)
            )
            if exec_row:
                logger.info(
                    f"[{req_id}] Duplicate execution request detected in DB for Execution ID: {request.execution_id}. "
                    f"Returning cached result."
                )
                import json
                res_data = None
                if exec_row["result"]:
                    try:
                        res_data = json.loads(exec_row["result"])
                    except Exception:
                        pass
                return ToolResult(
                    success=(exec_row["status"] == "SUCCESS"),
                    data=res_data,
                    error=None if exec_row["status"] == "SUCCESS" else "Cached failure.",
                    execution_duration_ms=0.0,
                    request_id=req_id,
                    step_id=request.step_id,
                    execution_id=request.execution_id
                )
        
        result = None
        try:
            # 1. Permission and Risk Level Check
            self.security_engine.check_permission(tool.required_permission, tool.risk_level)

            # 2. Input Validation
            validated_args = tool.validate_arguments(arguments)

            # 3. Path Validation
            # Validate declared path parameters
            for field_name in tool.path_parameters:
                field_value = getattr(validated_args, field_name, None)
                if field_value:
                    resolved_path = self.security_engine.validate_path(field_value)
                    setattr(validated_args, field_name, resolved_path)

            # Fail-safe: Reject any parameter containing path-like keywords in the field name
            # if it was not explicitly declared in path_parameters.
            for field_name, field_value in validated_args.model_dump().items():
                if field_name not in tool.path_parameters:
                    name_lower = field_name.lower()
                    if any(kw in name_lower for kw in ("path", "dir", "folder", "file", "location", "dest", "src", "target")):
                        raise SecurityException(
                            f"Security Violation: Parameter '{field_name}' suggests a path but is "
                            f"not declared in the tool's path_parameters metadata."
                        )

            # Central Quota Check for file writes
            if name == "filesystem.create_text_file":
                content_len = len(arguments.get("content", "").encode("utf-8"))
                target_path = getattr(validated_args, "path", None)
                if target_path:
                    self.security_engine.check_workspace_quota(content_len, overwrite_file_path=target_path)

            # 4. Tool Execution
            result_model = tool.execute(validated_args)
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            
            # Log Success
            AuditLogEntry.log(
                request_id=req_id,
                tool_name=name,
                risk_level=tool.risk_level,
                success=True,
                duration_ms=duration_ms,
                arguments=arguments
            )
            
            result = ToolResult(
                success=True,
                data=result_model.model_dump(),
                execution_duration_ms=duration_ms,
                request_id=req_id,
                step_id=request.step_id,
                execution_id=request.execution_id
            )

        except PermissionDeniedException as pde:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            AuditLogEntry.log(req_id, name, tool.risk_level, False, duration_ms, arguments, "PERMISSION_DENIED", str(pde))
            result = ToolResult(success=False, error=str(pde), error_category="PERMISSION_DENIED", execution_duration_ms=duration_ms, request_id=req_id, step_id=request.step_id, execution_id=request.execution_id)
            
        except InvalidPathException as ipe:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            AuditLogEntry.log(req_id, name, tool.risk_level, False, duration_ms, arguments, "INVALID_PATH", str(ipe))
            result = ToolResult(success=False, error="Access Denied: Path resides outside approved workspace.", error_category="INVALID_PATH", execution_duration_ms=duration_ms, request_id=req_id, step_id=request.step_id, execution_id=request.execution_id)
            
        except ValidationError as ve:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            AuditLogEntry.log(req_id, name, tool.risk_level, False, duration_ms, arguments, "VALIDATION_ERROR", str(ve))
            result = ToolResult(success=False, error="Input validation failed.", error_category="VALIDATION_ERROR", execution_duration_ms=duration_ms, request_id=req_id, step_id=request.step_id, execution_id=request.execution_id)
            
        except FileNotFoundError as fnf:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            AuditLogEntry.log(req_id, name, tool.risk_level, False, duration_ms, arguments, "FILE_NOT_FOUND", str(fnf))
            result = ToolResult(success=False, error="The requested file or directory does not exist.", error_category="FILE_NOT_FOUND", execution_duration_ms=duration_ms, request_id=req_id, step_id=request.step_id, execution_id=request.execution_id)

        except SecurityException as se:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            AuditLogEntry.log(req_id, name, tool.risk_level, False, duration_ms, arguments, "SECURITY_VIOLATION", str(se))
            result = ToolResult(success=False, error=str(se), error_category="SECURITY_VIOLATION", execution_duration_ms=duration_ms, request_id=req_id, step_id=request.step_id, execution_id=request.execution_id)

        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            AuditLogEntry.log(req_id, name, tool.risk_level, False, duration_ms, arguments, "EXECUTION_ERROR", str(e))
            result = ToolResult(success=False, error="An unexpected error occurred during execution.", error_category="EXECUTION_ERROR", execution_duration_ms=duration_ms, request_id=req_id, step_id=request.step_id, execution_id=request.execution_id)

        # Cache result if request.execution_id is set and tool is mutating
        if request.execution_id and not tool.read_only and result:
            import json
            res_str = json.dumps(result.data or {})
            status_str = "SUCCESS" if result.success else "FAILED"
            self.security_engine.db.execute_write(
                """
                INSERT OR REPLACE INTO executions (execution_id, request_id, step_id, status, started_at, completed_at, result)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (request.execution_id, req_id, request.step_id or "unknown", status_str, start_time, time.time(), res_str)
            )
            
        return result

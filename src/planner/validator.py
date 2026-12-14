from typing import Dict, Set, List
from src.core.config.config import settings
from src.core.exceptions.base import AIOSBaseException
from src.planner.models import TaskPlan, PlanStep
from src.tools.registry import ToolRegistry
from src.security.engine import SecurityEngine
from src.security.models import RiskLevel
from pydantic import ValidationError

class PlanValidationException(AIOSBaseException):
    """Raised when task plan validation fails."""
    pass

class PlanValidator:
    def __init__(self, registry: ToolRegistry, security_engine: SecurityEngine):
        self.registry = registry
        self.security_engine = security_engine

    def validate(self, plan: TaskPlan) -> None:
        """Perform comprehensive pre-execution validation on a TaskPlan.
        
        Raises PlanValidationException if any check fails.
        """
        # 1. Step Count Limit Check
        if len(plan.steps) == 0:
            raise PlanValidationException("Plan validation failed: Plan cannot be empty.")
            
        if len(plan.steps) > settings.MAX_PLAN_STEPS:
            raise PlanValidationException(
                f"Plan validation failed: Plan steps count ({len(plan.steps)}) "
                f"exceeds maximum allowed limit ({settings.MAX_PLAN_STEPS})."
            )

        step_ids: Set[str] = set()
        exec_ids: Set[str] = set()
        sequences: Set[int] = set()
        steps_map: Dict[str, PlanStep] = {}

        # 2. Check Step and Execution ID Uniqueness, and sequences
        for step in plan.steps:
            if step.step_id in step_ids:
                raise PlanValidationException(f"Plan validation failed: Duplicate step_id '{step.step_id}' detected.")
            step_ids.add(step.step_id)
            steps_map[step.step_id] = step

            if step.execution_id:
                if step.execution_id in exec_ids:
                    raise PlanValidationException(f"Plan validation failed: Duplicate execution_id '{step.execution_id}' detected.")
                exec_ids.add(step.execution_id)

            if step.sequence in sequences:
                raise PlanValidationException(f"Plan validation failed: Duplicate sequence number '{step.sequence}' detected.")
            sequences.add(step.sequence)

        # 3. Dependency Validation & Cycle Detection
        adj_list: Dict[str, List[str]] = {step.step_id: [] for step in plan.steps}
        for step in plan.steps:
            for dep in step.depends_on:
                if dep not in step_ids:
                    raise PlanValidationException(
                        f"Plan validation failed: Step '{step.step_id}' depends on "
                        f"non-existent step_id '{dep}'."
                    )
                if dep == step.step_id:
                    raise PlanValidationException(f"Plan validation failed: Step '{step.step_id}' has self-dependency.")
                adj_list[dep].append(step.step_id)  # dep -> step

        # Check for circular dependencies using DFS graph coloring
        # 0 = unvisited, 1 = visiting, 2 = visited
        visited: Dict[str, int] = {step.step_id: 0 for step in plan.steps}
        
        def has_cycle(u: str) -> bool:
            visited[u] = 1
            for v in adj_list[u]:
                if visited[v] == 1:
                    return True
                if visited[v] == 0:
                    if has_cycle(v):
                        return True
            visited[u] = 2
            return False

        for step in plan.steps:
            if visited[step.step_id] == 0:
                if has_cycle(step.step_id):
                    raise PlanValidationException("Plan validation failed: Circular dependency detected in steps graph.")

        # 4. Dry-run Validation of Tool existence, arguments, permissions, and paths
        for step in plan.steps:
            # Check tool exists
            try:
                tool = self.registry.get_tool(step.tool_name)
            except KeyError:
                raise PlanValidationException(
                    f"Plan validation failed: Step '{step.step_id}' references "
                    f"unknown tool '{step.tool_name}'."
                )

            # Check permissions and risk levels of each tool
            try:
                self.security_engine.check_permission(tool.required_permission, tool.risk_level)
            except Exception as pe:
                raise PlanValidationException(
                    f"Plan validation failed: Step '{step.step_id}' violates security policy. "
                    f"Reason: {str(pe)}"
                )

            # Check arguments conform to tool's schema
            try:
                validated_args = tool.validate_arguments(step.arguments)
            except ValidationError as ve:
                raise PlanValidationException(
                    f"Plan validation failed: Step '{step.step_id}' arguments validation failed: {str(ve)}"
                )

            # Check path containment dry-run
            for field_name in tool.path_parameters:
                field_value = getattr(validated_args, field_name, None)
                if field_value:
                    try:
                        self.security_engine.validate_path(field_value)
                    except Exception as ipe:
                        raise PlanValidationException(
                            f"Plan validation failed: Step '{step.step_id}' path validation failed: {str(ipe)}"
                        )

            # Fail-safe parameter checks
            for field_name, field_value in validated_args.model_dump().items():
                if field_name not in tool.path_parameters:
                    name_lower = field_name.lower()
                    if any(kw in name_lower for kw in ("path", "dir", "folder", "file", "location", "dest", "src", "target")):
                        raise PlanValidationException(
                            f"Plan validation failed: Step '{step.step_id}' parameter '{field_name}' "
                            f"suggests a path but is not declared in the tool's path_parameters metadata."
                        )

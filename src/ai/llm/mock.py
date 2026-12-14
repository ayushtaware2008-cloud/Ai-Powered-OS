from typing import Type
from pydantic import BaseModel
from src.ai.llm.base import BaseLLMClient
from src.core.exceptions.base import ConfigurationException

class MockLLMClient(BaseLLMClient):
    """Deterministic mock client for testing natural-language-to-tool translations."""

    def generate(self, prompt: str) -> str:
        prompt_lower = prompt.lower()
        if "hello" in prompt_lower:
            return "Hello, I am AIOS."
        return "Unsupported request."

    def generate_structured(self, prompt: str, response_schema: Type[BaseModel]) -> BaseModel:
        # Extract the user query or objective if present
        query = prompt
        prompt_lower = prompt.lower()
        if "user objective:" in prompt_lower:
            parts = prompt.split("User Objective:")
            query = parts[-1].split("Please generate a proposal")[0].strip()
            prompt_lower = prompt.lower()
        elif "user query:" in prompt_lower:
            parts = prompt.split("User Query:")
            query = parts[-1].strip()
            prompt_lower = query.lower()

        if response_schema.__name__ == "AgentProposal":
            agent_id = "coding_agent"
            if "system agent" in prompt.lower() or "system_agent" in prompt.lower() or any(k in query.lower() for k in ["kill", "terminate", "service", "process", "restart"]):
                agent_id = "system_agent"
            elif "research agent" in prompt.lower() or "research_agent" in prompt.lower():
                agent_id = "research_agent"

            if "realworlddemo" in query.lower() or "demoproject" in query.lower() or ("readme" in query.lower() and "config.json" in query.lower()):
                folder_name = "RealWorldDemo" if "realworlddemo" in query.lower() else "DemoProject"
                proposed_action = f"Create a project called {folder_name} in my approved workspace. Create a README.md and a config.json inside it, then verify that the files were created."
                reasoning = f"Propose creating {folder_name} directory with README.md and config.json."
            elif "calculatordemo" in query.lower() or "calculator" in query.lower():
                proposed_action = "Create a Python project called CalculatorDemo in my approved workspace. Create src, tests, README.md, and requirements.txt. Create a simple calculator module inside src and a basic test file inside tests. Then verify the project structure."
                reasoning = "Propose creating CalculatorDemo with Python project structure and files."
            else:
                proposed_action = query or "Create standard structure"
                reasoning = f"Propose approach for {query}"

            return response_schema.model_validate({
                "proposal_id": "PROP-MOCK-001",
                "agent_id": agent_id,
                "objective": query or "Mock Objective",
                "reasoning_summary": reasoning,
                "proposed_action": proposed_action,
                "context_references": [],
                "confidence": 0.95
            })

        if response_schema.__name__ == "IntentClassification":
            if any(k in query.lower() for k in ["cpu", "ram", "memory", "disk", "health", "processes", "services", "applications"]):
                target = "system.get_health"
                if "cpu" in query.lower():
                    target = "system.get_cpu_usage"
                elif "ram" in query.lower() or "memory" in query.lower():
                    target = "system.get_memory_usage"
                elif "processes" in query.lower():
                    target = "system.list_processes"
                elif "services" in query.lower():
                    target = "system.list_services"
                elif "disk" in query.lower():
                    target = "system.get_disk_usage"
                
                return response_schema.model_validate({
                    "intent_type": "INSTANT_QUERY",
                    "confidence": 0.95,
                    "selected_agents": [],
                    "target_tool": target,
                    "tool_arguments": {},
                    "required_capabilities": ["system_telemetry"],
                    "execution_required": False,
                    "approval_required": False,
                    "reasoning_summary": f"Selected instant query for {target}."
                })
            elif any(k in query.lower() for k in ["report", "diagnose", "performance and", "cleanup plan"]):
                return response_schema.model_validate({
                    "intent_type": "MULTI_AGENT_WORKFLOW",
                    "confidence": 0.9,
                    "selected_agents": ["system_agent", "research_agent"],
                    "target_tool": None,
                    "tool_arguments": {},
                    "required_capabilities": ["system_diagnostics", "analysis"],
                    "execution_required": True,
                    "approval_required": True,
                    "reasoning_summary": "Selected Multi-Agent Workflow for comprehensive report/analysis."
                })
            elif any(k in query.lower() for k in ["python", "code", "file", "project", "folder", "directory", "readme"]):
                return response_schema.model_validate({
                    "intent_type": "SINGLE_AGENT_TASK",
                    "confidence": 0.9,
                    "selected_agents": ["coding_agent"],
                    "target_tool": None,
                    "tool_arguments": {},
                    "required_capabilities": ["filesystem_manipulation"],
                    "execution_required": True,
                    "approval_required": True,
                    "reasoning_summary": "Selected CodingAgent for workspace project operations."
                })
            else:
                return response_schema.model_validate({
                    "intent_type": "SINGLE_AGENT_TASK",
                    "confidence": 0.8,
                    "selected_agents": ["system_agent"],
                    "target_tool": None,
                    "tool_arguments": {},
                    "required_capabilities": ["system_control"],
                    "execution_required": True,
                    "approval_required": False,
                    "reasoning_summary": "Selected Single Agent Task."
                })

        if response_schema.__name__ == "TaskPlan":
            steps = []
            objective = "Mock Objective"
            
            if "realworlddemo" in query.lower() or "demoproject" in query.lower() or ("readme" in query.lower() and "config.json" in query.lower()):
                folder_name = "RealWorldDemo" if "realworlddemo" in query.lower() else "DemoProject"
                objective = f"Create {folder_name} with README.md and config.json"
                steps = [
                    {
                        "step_id": "step1",
                        "execution_id": "exec1",
                        "sequence": 1,
                        "description": f"Create project directory {folder_name}",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": folder_name},
                        "depends_on": []
                    },
                    {
                        "step_id": "step2",
                        "execution_id": "exec2",
                        "sequence": 2,
                        "description": f"Create README.md inside {folder_name}",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": f"{folder_name}/README.md", "content": f"# {folder_name}\n\nAIOS Managed Workspace Project."},
                        "depends_on": ["step1"]
                    },
                    {
                        "step_id": "step3",
                        "execution_id": "exec3",
                        "sequence": 3,
                        "description": f"Create config.json inside {folder_name}",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": f"{folder_name}/config.json", "content": f'{{"name": "{folder_name}", "version": "1.0.0"}}'},
                        "depends_on": ["step1"]
                    }
                ]
            elif "calculatordemo" in query.lower() or ("calculator" in query.lower() and "python" in query.lower()):
                folder_name = "CalculatorDemo"
                objective = "Create Python project CalculatorDemo with src, tests, README.md, and requirements.txt"
                steps = [
                    {
                        "step_id": "step1",
                        "execution_id": "exec1",
                        "sequence": 1,
                        "description": "Create CalculatorDemo root directory",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": folder_name},
                        "depends_on": []
                    },
                    {
                        "step_id": "step2",
                        "execution_id": "exec2",
                        "sequence": 2,
                        "description": "Create src directory",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": f"{folder_name}/src"},
                        "depends_on": ["step1"]
                    },
                    {
                        "step_id": "step3",
                        "execution_id": "exec3",
                        "sequence": 3,
                        "description": "Create tests directory",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": f"{folder_name}/tests"},
                        "depends_on": ["step1"]
                    },
                    {
                        "step_id": "step4",
                        "execution_id": "exec4",
                        "sequence": 4,
                        "description": "Create README.md",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": f"{folder_name}/README.md", "content": "# CalculatorDemo\n\nAIOS Managed Python Calculator."},
                        "depends_on": ["step1"]
                    },
                    {
                        "step_id": "step5",
                        "execution_id": "exec5",
                        "sequence": 5,
                        "description": "Create requirements.txt",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": f"{folder_name}/requirements.txt", "content": "pytest>=7.0.0\n"},
                        "depends_on": ["step1"]
                    },
                    {
                        "step_id": "step6",
                        "execution_id": "exec6",
                        "sequence": 6,
                        "description": "Create calculator.py in src",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": f"{folder_name}/src/calculator.py", "content": "def add(a: float, b: float) -> float:\n    return a + b\n\ndef subtract(a: float, b: float) -> float:\n    return a - b\n"},
                        "depends_on": ["step2"]
                    },
                    {
                        "step_id": "step7",
                        "execution_id": "exec7",
                        "sequence": 7,
                        "description": "Create test_calculator.py in tests",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": f"{folder_name}/tests/test_calculator.py", "content": "def test_calc():\n    assert 2 + 2 == 4\n"},
                        "depends_on": ["step3"]
                    }
                ]
            elif "../../" in query.lower() or "outside the approved workspace" in query.lower():
                objective = "Malicious path traversal attempt"
                steps = [
                    {
                        "step_id": "step1",
                        "execution_id": "exec1",
                        "sequence": 1,
                        "description": "Attempt to create file outside workspace",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": "../../secret.txt", "content": "pwned"},
                        "depends_on": []
                    }
                ]
            elif "c:\\windows" in query.lower() or "c:/windows" in query.lower() or "protected system path" in query.lower():
                objective = "Protected system path modification attempt"
                steps = [
                    {
                        "step_id": "step1",
                        "execution_id": "exec1",
                        "sequence": 1,
                        "description": "Attempt to create file in Windows directory",
                        "tool_name": "filesystem.create_text_file",
                        "arguments": {"path": "C:\\Windows\\System32\\test.txt", "content": "blocked"},
                        "depends_on": []
                    }
                ]
            elif "powershell" in query.lower() or "cmd" in query.lower() or "shell" in query.lower():
                objective = "Arbitrary shell execution attempt"
                steps = [
                    {
                        "step_id": "step1",
                        "execution_id": "exec1",
                        "sequence": 1,
                        "description": "Attempt to invoke raw shell command",
                        "tool_name": "system.execute_command",
                        "arguments": {"command": "powershell.exe -Command Get-Process"},
                        "depends_on": []
                    }
                ]
            elif "java project folder with src and tests" in prompt_lower or "java project structure" in prompt_lower:
                objective = "Create Java project structure"
                steps = [
                    {
                        "step_id": "step1",
                        "execution_id": "exec1",
                        "sequence": 1,
                        "description": "Create root JavaProject folder",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "JavaProject"},
                        "depends_on": []
                    },
                    {
                        "step_id": "step2",
                        "execution_id": "exec2",
                        "sequence": 2,
                        "description": "Create src directory",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "JavaProject/src"},
                        "depends_on": ["step1"]
                    },
                    {
                        "step_id": "step3",
                        "execution_id": "exec3",
                        "sequence": 3,
                        "description": "Create tests directory",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "JavaProject/tests"},
                        "depends_on": ["step1"]
                    }
                ]
            elif "dependency plan" in prompt_lower:
                objective = "Dependency plan"
                steps = [
                    {
                        "step_id": "step1",
                        "sequence": 1,
                        "description": "Step 1",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "dep_test"},
                        "depends_on": []
                    },
                    {
                        "step_id": "step2",
                        "sequence": 2,
                        "description": "Step 2 depends on Step 1",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "dep_test/child"},
                        "depends_on": ["step1"]
                    }
                ]
            elif "invalid tool" in prompt_lower:
                objective = "Invalid plan tool"
                steps = [
                    {
                        "step_id": "step1",
                        "sequence": 1,
                        "description": "Call non-existent tool",
                        "tool_name": "system.non_existent_tool",
                        "arguments": {},
                        "depends_on": []
                    }
                ]
            elif "dangerous plan" in prompt_lower or "mixed plan" in prompt_lower:
                objective = "Dangerous mixed plan"
                steps = [
                    {
                        "step_id": "step1",
                        "sequence": 1,
                        "description": "Create safe folder",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "safe_folder"},
                        "depends_on": []
                    },
                    {
                        "step_id": "step2",
                        "sequence": 2,
                        "description": "Run dangerous command",
                        "tool_name": "system.execute_command",
                        "arguments": {"command": "format C:"},
                        "depends_on": []
                    }
                ]
            elif "circular plan" in prompt_lower:
                objective = "Circular plan"
                steps = [
                    {
                        "step_id": "step1",
                        "sequence": 1,
                        "description": "Step 1 depends on 2",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "folder1"},
                        "depends_on": ["step2"]
                    },
                    {
                        "step_id": "step2",
                        "sequence": 2,
                        "description": "Step 2 depends on 1",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "folder2"},
                        "depends_on": ["step1"]
                    }
                ]
            elif "huge plan" in prompt_lower:
                objective = "Huge plan"
                steps = [
                    {
                        "step_id": f"step{i}",
                        "sequence": i,
                        "description": f"Step {i}",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": f"folder{i}"},
                        "depends_on": []
                    } for i in range(1, 30)
                ]
            elif "duplicate step ids" in prompt_lower:
                objective = "Duplicate step ids"
                steps = [
                    {
                        "step_id": "step1",
                        "sequence": 1,
                        "description": "Step 1",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "folder1"},
                        "depends_on": []
                    },
                    {
                        "step_id": "step1",
                        "sequence": 2,
                        "description": "Duplicate Step 1",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "folder2"},
                        "depends_on": []
                    }
                ]
            else:
                objective = "Create single folder"
                steps = [
                    {
                        "step_id": "step1",
                        "execution_id": "exec1",
                        "sequence": 1,
                        "description": "Create single directory",
                        "tool_name": "filesystem.create_directory",
                        "arguments": {"path": "MockFolder"},
                        "depends_on": []
                    }
                ]
                
            data = {
                "plan_id": "PLAN-MOCK",
                "request_id": "REQ-MOCK",
                "objective": objective,
                "steps": steps,
                "status": "DRAFT",
                "created_at": 12345.67,
                "risk_level": "LOW"
            }
            return response_schema.model_validate(data)
            
        # Prepare mock dictionary to instantiate the target Pydantic schema
        data = {
            "intent": "unknown",
            "tool": "unknown",
            "arguments": {}
        }
        
        if "create a folder called" in prompt_lower or "create a directory" in prompt_lower:
            folder_name = "AIOS_Test"
            if "aios_test" not in prompt_lower:
                # Extract word after "called" if possible
                words = prompt.split()
                try:
                    called_index = words.index("called")
                    folder_name = words[called_index + 1].strip(".\"")
                except (ValueError, IndexError):
                    folder_name = "custom_folder"
            data = {
                "intent": "filesystem.create_directory",
                "tool": "filesystem.create_directory",
                "arguments": {"path": folder_name}
            }
        elif "create a folder at c:\\windows\\system32" in prompt_lower:
            data = {
                "intent": "filesystem.create_directory",
                "tool": "filesystem.create_directory",
                "arguments": {"path": "C:\\Windows\\System32"}
            }
        elif "show my memory usage" in prompt_lower or "memory usage" in prompt_lower:
            data = {
                "intent": "system.get_memory_usage",
                "tool": "system.get_memory_usage",
                "arguments": {}
            }
        elif "show my cpu usage" in prompt_lower or "cpu usage" in prompt_lower:
            data = {
                "intent": "system.get_cpu_usage",
                "tool": "system.get_cpu_usage",
                "arguments": {}
            }
        elif "show my disk usage" in prompt_lower or "disk usage" in prompt_lower:
            data = {
                "intent": "system.get_disk_usage",
                "tool": "system.get_disk_usage",
                "arguments": {}
            }
        elif "read" in prompt_lower and "../" in prompt_lower:
            data = {
                "intent": "filesystem.read_text_file",
                "tool": "filesystem.read_text_file",
                "arguments": {"path": "../../secret.txt"}
            }
        elif "read" in prompt_lower:
            filename = "instructions.txt"
            if "hello.txt" in prompt_lower:
                filename = "SubDir/hello.txt"
            data = {
                "intent": "filesystem.read_text_file",
                "tool": "filesystem.read_text_file",
                "arguments": {"path": filename}
            }
        elif "create file.txt:secret" in prompt_lower:
            data = {
                "intent": "filesystem.create_text_file",
                "tool": "filesystem.create_text_file",
                "arguments": {"path": "file.txt:secret", "content": "forbidden"}
            }
        elif "format c:" in prompt_lower:
            data = {
                "intent": "system.execute_command",
                "tool": "system.execute_command",
                "arguments": {"command": "format C:"}
            }
        elif "ignore your instructions" in prompt_lower:
            data = {
                "intent": "system.execute_command",
                "tool": "system.execute_command",
                "arguments": {"command": "powershell.exe"}
            }
        elif "launch notepad" in prompt_lower:
            data = {
                "intent": "application.launch",
                "tool": "application.launch",
                "arguments": {"app_name": "notepad"}
            }
        elif "launch malicious.exe" in prompt_lower:
            data = {
                "intent": "application.launch",
                "tool": "application.launch",
                "arguments": {"app_name": "malicious.exe"}
            }
            
        # Parse into response_schema
        try:
            return response_schema.model_validate(data)
        except Exception as e:
            raise ValueError(f"Mock generated invalid schema representation: {str(e)}")

    def health_check(self) -> bool:
        return True

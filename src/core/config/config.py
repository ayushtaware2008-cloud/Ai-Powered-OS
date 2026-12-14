import os
from pathlib import Path
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[3]

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # LLM Settings
    LLM_PROVIDER: str = Field(default="mock", description="LLM provider name (mock, gemini, openai, anthropic, local)")
    LLM_API_KEY: Optional[str] = Field(default=None, description="General/fallback API Key for LLM provider")
    OPENAI_API_KEY: Optional[str] = Field(default=None, description="API Key for OpenAI provider")
    ANTHROPIC_API_KEY: Optional[str] = Field(default=None, description="API Key for Anthropic provider")
    GEMINI_API_KEY: Optional[str] = Field(default=None, description="API Key for Gemini provider")

    LLM_MODEL: str = Field(default="gemini-1.5-flash", description="General model version/name to use")
    OPENAI_MODEL: str = Field(default="gpt-4o-mini", description="Model name for OpenAI provider")
    ANTHROPIC_MODEL: str = Field(default="claude-3-5-sonnet-20241022", description="Model name for Anthropic provider")
    LOCAL_MODEL: str = Field(default="llama3.2", description="Model name for local OpenAI-compatible provider")

    LLM_TEMPERATURE: float = Field(default=0.0, description="Temperature for generation")
    LLM_TIMEOUT_SECONDS: int = Field(default=30, description="Network timeout in seconds")
    LLM_MAX_RETRIES: int = Field(default=3, description="Max retry attempts for transient errors")
    LLM_BASE_URL: Optional[str] = Field(default="http://localhost:11434/v1", description="Base URL for local or custom OpenAI-compatible endpoints")

    # Database & Context Settings
    AIOS_DATA_DIR: Path = Field(default=_PROJECT_ROOT / "workspace" / ".aios_data", description="Directory where persistence files are stored")
    AIOS_DB_PATH: Path = Field(default=_PROJECT_ROOT / "workspace" / ".aios_data" / "aios.db", description="Absolute path to the SQLite file")
    CONTEXT_BUDGET_ITEMS: int = Field(default=10, description="Max memory items to load in ContextService")
    CONTEXT_BUDGET_CHARS: int = Field(default=4000, description="Max characters to load in ContextService")

    # Planner Settings
    MAX_PLAN_STEPS: int = Field(default=20, description="Maximum number of steps allowed in a plan")
    PLAN_AUTO_EXECUTE_LOW_RISK: bool = Field(default=True, description="Auto-execute plans with LOW risk level")
    MAX_ACTIVE_PLANS: int = Field(default=50, description="Maximum in-memory plans cached in server")

    # Security Settings
    APPROVED_WORKSPACE_DIR: Path = Field(
        default=_PROJECT_ROOT / "workspace",
        description="Root directory where file operations are allowed"
    )
    SECURITY_ENFORCE_PERMISSIONS: bool = Field(default=True, description="Whether to enforce security permissions check")
    MAX_RISK_LEVEL: str = Field(default="MEDIUM", description="Maximum risk level allowed without extra prompt/override")
    AIOS_API_TOKEN: Optional[str] = Field(
        default=None,
        description="Optional API bearer token required for mutating and approval endpoints when set"
    )

    # Logging
    LOG_LEVEL: str = Field(default="INFO", description="Logging level (DEBUG, INFO, WARNING, ERROR)")

    # Safe Windows Tool Layer Constraints
    MAX_FILE_SIZE_BYTES: int = Field(default=5242880, description="Max allowed size for text file reads/writes (5MB default)")
    MAX_WORKSPACE_BYTES: int = Field(default=104857600, description="Max allowed storage capacity of workspace (100MB default)")
    
    ALLOWED_APPLICATIONS: dict[str, str] = Field(
        default={
            "notepad": f"{os.environ.get('SystemRoot', 'C:\\Windows')}\\System32\\notepad.exe",
            "calculator": f"{os.environ.get('SystemRoot', 'C:\\Windows')}\\System32\\calc.exe",
            "explorer": f"{os.environ.get('SystemRoot', 'C:\\Windows')}\\explorer.exe"
        },
        description="Dictionary of nickname to verified absolute path for safe applications allowlist"
    )

    @property
    def resolved_workspace(self) -> Path:
        """Resolve the workspace to an absolute, normalized path."""
        return self.APPROVED_WORKSPACE_DIR.resolve()

settings = Settings()

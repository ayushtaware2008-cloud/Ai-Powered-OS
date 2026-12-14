import os
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field
from src.security.models import RiskLevel, PermissionType
from src.tools.base import BaseTool
from src.core.config.config import settings

# --- SCHEMAS ---

class CreateDirectoryInput(BaseModel):
    path: Path = Field(description="The directory path to create relative to the workspace.")

class CreateDirectoryOutput(BaseModel):
    success: bool
    message: str
    created_path: str

class ListDirectoryInput(BaseModel):
    path: Optional[Path] = Field(default=None, description="The directory path to list. Defaults to the workspace root.")

class FileEntry(BaseModel):
    name: str
    is_dir: bool
    size_bytes: int

class ListDirectoryOutput(BaseModel):
    success: bool
    path: str
    items: List[FileEntry]

class ReadTextFileInput(BaseModel):
    path: Path = Field(description="The path of the text file to read.")

class ReadTextFileOutput(BaseModel):
    success: bool
    content: str
    size_bytes: int

class CreateTextFileInput(BaseModel):
    path: Path = Field(description="The path of the text file to write.")
    content: str = Field(description="The text content to write.")

class CreateTextFileOutput(BaseModel):
    success: bool
    message: str
    written_bytes: int

# --- TOOLS ---

class CreateDirectoryTool(BaseTool):
    name = "filesystem.create_directory"
    description = "Create a directory inside the approved workspace."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.FILESYSTEM_WRITE
    input_schema = CreateDirectoryInput
    output_schema = CreateDirectoryOutput
    path_parameters = ["path"]
    read_only = False

    def execute(self, arguments: CreateDirectoryInput) -> CreateDirectoryOutput:
        target = arguments.path
        target.mkdir(parents=True, exist_ok=True)
        return CreateDirectoryOutput(
            success=True,
            message=f"Directory created successfully.",
            created_path=str(target)
        )

class ListDirectoryTool(BaseTool):
    name = "filesystem.list_directory"
    description = "List files and directories inside a workspace path."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.FILESYSTEM_READ
    input_schema = ListDirectoryInput
    output_schema = ListDirectoryOutput
    path_parameters = ["path"]

    def execute(self, arguments: ListDirectoryInput) -> ListDirectoryOutput:
        target = arguments.path or settings.resolved_workspace
        
        if not target.exists():
            raise FileNotFoundError(f"Directory '{target}' does not exist.")
        if not target.is_dir():
            raise NotADirectoryError(f"Path '{target}' is not a directory.")
            
        items = []
        for entry in target.iterdir():
            stat = entry.stat()
            items.append(FileEntry(
                name=entry.name,
                is_dir=entry.is_dir(),
                size_bytes=0 if entry.is_dir() else stat.st_size
            ))
        return ListDirectoryOutput(
            success=True,
            path=str(target),
            items=items
        )

class ReadTextFileTool(BaseTool):
    name = "filesystem.read_text_file"
    description = "Read the contents of a text file inside the workspace (UTF-8 encoded)."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.FILESYSTEM_READ
    input_schema = ReadTextFileInput
    output_schema = ReadTextFileOutput
    path_parameters = ["path"]

    def execute(self, arguments: ReadTextFileInput) -> ReadTextFileOutput:
        target = arguments.path
        if not target.exists():
            raise FileNotFoundError(f"File '{target}' does not exist.")
        if not target.is_file():
            raise IsADirectoryError(f"Path '{target}' is a directory, not a file.")
            
        # File size check
        size = target.stat().st_size
        if size > settings.MAX_FILE_SIZE_BYTES:
            raise ValueError(f"File size {size} bytes exceeds the maximum allowed size of {settings.MAX_FILE_SIZE_BYTES} bytes.")
            
        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ValueError("File content is not valid UTF-8 text.")
            
        return ReadTextFileOutput(
            success=True,
            content=content,
            size_bytes=size
        )

class CreateTextFileTool(BaseTool):
    name = "filesystem.create_text_file"
    description = "Create or overwrite a text file with specified content inside the workspace."
    risk_level = RiskLevel.LOW
    required_permission = PermissionType.FILESYSTEM_WRITE
    input_schema = CreateTextFileInput
    output_schema = CreateTextFileOutput
    path_parameters = ["path"]
    read_only = False

    def execute(self, arguments: CreateTextFileInput) -> CreateTextFileOutput:
        target = arguments.path
        content_bytes = arguments.content.encode("utf-8")
        
        if len(content_bytes) > settings.MAX_FILE_SIZE_BYTES:
            raise ValueError(f"Content size {len(content_bytes)} bytes exceeds the maximum allowed size of {settings.MAX_FILE_SIZE_BYTES} bytes.")
            
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content_bytes)
        
        return CreateTextFileOutput(
            success=True,
            message="File created successfully.",
            written_bytes=len(content_bytes)
        )

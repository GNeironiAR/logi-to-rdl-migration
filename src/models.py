"""
Data models for Logi to RDL migration pipeline.
"""
from dataclasses import dataclass, field
from typing import List, Dict, Optional
from datetime import datetime
from enum import Enum


class ValidationStatus(Enum):
    """Validation check status."""
    PASS = "PASS"
    FAIL = "FAIL"
    WARNING = "WARNING"
    SKIPPED = "SKIPPED"


class MigrationStatus(Enum):
    """Overall migration status for a report."""
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    WARNING = "WARNING"


@dataclass
class DataSource:
    """Represents a data source connection in Logi report."""
    connection_id: str


@dataclass
class Parameter:
    """Represents a report parameter."""
    name: str
    default_value: str
    data_type: str  # DateTime, Text, Number


@dataclass
class Query:
    """Represents a SQL query from DataLayer."""
    id: str
    connection_id: str
    sql_source: str
    parameters_used: List[str] = field(default_factory=list)


@dataclass
class VisualComponent:
    """Represents a visual component (Chart, DataTable, etc)."""
    component_type: str  # "Chart", "DataTable", "Label"
    component_id: str
    data_layer_id: str
    properties: Dict[str, any] = field(default_factory=dict)


@dataclass
class ReportMetadata:
    """Basic report metadata."""
    report_id: str
    caption: str
    description: str = ""


@dataclass
class ExtractedReport:
    """Complete extracted data from a .lgx file."""
    source_file: str
    extraction_timestamp: str
    metadata: ReportMetadata
    data_sources: List[DataSource]
    parameters: List[Parameter]
    queries: List[Query]
    visuals: List[VisualComponent]

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "source_file": self.source_file,
            "extraction_timestamp": self.extraction_timestamp,
            "metadata": {
                "report_id": self.metadata.report_id,
                "caption": self.metadata.caption,
                "description": self.metadata.description
            },
            "data_sources": [{"connection_id": ds.connection_id} for ds in self.data_sources],
            "parameters": [
                {
                    "name": p.name,
                    "default_value": p.default_value,
                    "data_type": p.data_type
                } for p in self.parameters
            ],
            "queries": [
                {
                    "id": q.id,
                    "connection_id": q.connection_id,
                    "sql_source": q.sql_source,
                    "parameters_used": q.parameters_used
                } for q in self.queries
            ],
            "visuals": [
                {
                    "component_type": v.component_type,
                    "component_id": v.component_id,
                    "data_layer_id": v.data_layer_id,
                    "properties": v.properties
                } for v in self.visuals
            ]
        }


@dataclass
class ValidationResult:
    """Result of a single validation check."""
    check_name: str
    passed: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def status(self) -> ValidationStatus:
        """Get validation status."""
        if not self.passed:
            return ValidationStatus.FAIL
        if self.warnings:
            return ValidationStatus.WARNING
        return ValidationStatus.PASS


@dataclass
class ReportValidation:
    """Complete validation results for a report."""
    source_file: str
    output_file: Optional[str]
    checks: List[ValidationResult]

    @property
    def all_passed(self) -> bool:
        """Check if all validation checks passed."""
        return all(check.passed for check in self.checks)

    @property
    def has_critical_errors(self) -> bool:
        """Check if there are critical errors (xml_schema, sql_integrity, parameters, datasources)."""
        critical_checks = ["xml_schema", "sql_integrity", "parameters", "datasources"]
        for check in self.checks:
            if check.check_name in critical_checks and not check.passed:
                return True
        return False


@dataclass
class MigrationResult:
    """Result of migrating a single report."""
    source: str
    output: Optional[str]
    status: MigrationStatus
    validation: Dict[str, str]  # check_name -> status
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    api_tokens_used: int = 0
    processing_time_ms: int = 0
    extraction_data: Optional[Dict] = None  # Data extracted from source file

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        result = {
            "source": self.source,
            "output": self.output,
            "status": self.status.value,
            "validation": self.validation,
            "errors": self.errors,
            "warnings": self.warnings,
            "api_tokens_used": self.api_tokens_used,
            "processing_time_ms": self.processing_time_ms
        }
        if self.extraction_data:
            result["extraction_data"] = self.extraction_data
        return result


@dataclass
class MigrationReport:
    """Complete migration report for all processed files."""
    timestamp: str
    total_files: int
    successful: int
    failed: int
    warnings: int
    results: List[MigrationResult]
    summary: Dict[str, any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "migration_run": {
                "timestamp": self.timestamp,
                "total_files": self.total_files,
                "successful": self.successful,
                "failed": self.failed,
                "warnings": self.warnings
            },
            "results": [r.to_dict() for r in self.results],
            "summary": self.summary
        }

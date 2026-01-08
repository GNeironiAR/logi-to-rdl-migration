"""
Module to generate migration reports.

This module implements Phase 4 of the migration pipeline: generating comprehensive
JSON reports of the migration process with statistics and results.
"""
import json
import logging
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any

from .models import (
    MigrationResult,
    MigrationReport,
    MigrationStatus,
    ReportValidation,
    ExtractedReport
)


logger = logging.getLogger(__name__)


class MigrationReporter:
    """
    Generates comprehensive migration reports.

    The reporter tracks all migration results and generates:
    - Per-file migration status
    - Validation results for each check
    - Summary statistics
    - Token usage and cost estimates
    - Processing time metrics
    """

    def __init__(self):
        """Initialize the migration reporter."""
        self.results: List[MigrationResult] = []
        self.start_time = datetime.utcnow()

    def add_result(
        self,
        source_file: str,
        output_file: str | None,
        validation: ReportValidation,
        api_tokens_used: int,
        processing_time_ms: int,
        errors: List[str] | None = None,
        warnings: List[str] | None = None,
        extracted_report: ExtractedReport | None = None
    ):
        """
        Add a migration result to the report.

        Args:
            source_file: Source .lgx file name
            output_file: Output .rdl file name (None if failed)
            validation: ReportValidation object with all checks
            api_tokens_used: Number of API tokens used
            processing_time_ms: Processing time in milliseconds
            errors: Additional error messages
            warnings: Additional warning messages
            extracted_report: ExtractedReport with all extracted components
        """
        # Determine overall status
        if validation.has_critical_errors:
            status = MigrationStatus.FAILED
        elif any(check.warnings for check in validation.checks):
            status = MigrationStatus.WARNING
        else:
            status = MigrationStatus.SUCCESS

        # Build validation status dictionary
        validation_status = {
            check.check_name: check.status.value
            for check in validation.checks
        }

        # Collect all errors and warnings
        all_errors = errors or []
        all_warnings = warnings or []

        for check in validation.checks:
            all_errors.extend(check.errors)
            all_warnings.extend(check.warnings)

        # Build extraction data if provided
        extraction_data = None
        if extracted_report:
            extraction_data = extracted_report.to_dict()

        # Create migration result
        result = MigrationResult(
            source=source_file,
            output=output_file,
            status=status,
            validation=validation_status,
            errors=all_errors,
            warnings=all_warnings,
            api_tokens_used=api_tokens_used,
            processing_time_ms=processing_time_ms,
            extraction_data=extraction_data
        )

        self.results.append(result)

        # Log result
        status_symbol = "[OK]" if status == MigrationStatus.SUCCESS else "[FAIL]"
        logger.info(f"{status_symbol} {source_file} -> {status.value}")

    def add_failed_result(
        self,
        source_file: str,
        error_message: str,
        api_tokens_used: int = 0,
        processing_time_ms: int = 0
    ):
        """
        Add a failed migration result.

        Args:
            source_file: Source .lgx file name
            error_message: Error message
            api_tokens_used: Number of API tokens used
            processing_time_ms: Processing time in milliseconds
        """
        result = MigrationResult(
            source=source_file,
            output=None,
            status=MigrationStatus.FAILED,
            validation={},
            errors=[error_message],
            warnings=[],
            api_tokens_used=api_tokens_used,
            processing_time_ms=processing_time_ms
        )

        self.results.append(result)
        logger.error(f"[FAIL] {source_file} -> FAILED: {error_message}")

    def generate_report(self) -> MigrationReport:
        """
        Generate complete migration report.

        Returns:
            MigrationReport object with all statistics
        """
        timestamp = datetime.utcnow().isoformat() + "Z"

        # Calculate statistics
        total_files = len(self.results)
        successful = sum(1 for r in self.results if r.status == MigrationStatus.SUCCESS)
        failed = sum(1 for r in self.results if r.status == MigrationStatus.FAILED)
        warnings = sum(1 for r in self.results if r.status == MigrationStatus.WARNING)

        # Calculate summary statistics
        summary = self._calculate_summary()

        report = MigrationReport(
            timestamp=timestamp,
            total_files=total_files,
            successful=successful,
            failed=failed,
            warnings=warnings,
            results=self.results,
            summary=summary
        )

        return report

    def _calculate_summary(self) -> Dict[str, Any]:
        """
        Calculate summary statistics.

        Returns:
            Dictionary with summary data
        """
        total_tokens = sum(r.api_tokens_used for r in self.results)
        total_time_ms = sum(r.processing_time_ms for r in self.results)

        # Estimate cost (approximate Claude pricing)
        # Assuming ~$3 per million input tokens, $15 per million output tokens
        # Using average of ~$9 per million tokens as rough estimate
        estimated_cost_usd = (total_tokens / 1_000_000) * 9.0

        # Count components migrated (from successful migrations only)
        successful_results = [
            r for r in self.results if r.status == MigrationStatus.SUCCESS
        ]

        summary = {
            "total_api_tokens_used": total_tokens,
            "total_processing_time_ms": total_time_ms,
            "average_processing_time_ms": (
                total_time_ms // len(self.results) if self.results else 0
            ),
            "estimated_cost_usd": round(estimated_cost_usd, 2)
        }

        return summary

    def save_report(self, report_path: str) -> str:
        """
        Save migration report to JSON file.

        Args:
            report_path: Path to save the report

        Returns:
            Path to saved report file
        """
        report = self.generate_report()

        # Ensure directory exists
        output_path = Path(report_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Write JSON
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(
                report.to_dict(),
                f,
                indent=2,
                ensure_ascii=False
            )

        logger.info(f"Report saved to {output_path}")
        return str(output_path)

    def print_console_summary(self):
        """
        Print a summary of the migration to console.
        """
        report = self.generate_report()

        print("\n" + "=" * 70)
        print("MIGRATION SUMMARY")
        print("=" * 70)
        print(f"Total files processed: {report.total_files}")
        print(f"Successful:            {report.successful}")
        print(f"Failed:                {report.failed}")
        print(f"Warnings:              {report.warnings}")
        print(f"\nTotal tokens used:     {report.summary['total_api_tokens_used']:,}")
        print(f"Estimated cost:        ${report.summary['estimated_cost_usd']:.2f}")
        print(f"Total time:            {report.summary['total_processing_time_ms'] / 1000:.1f}s")

        if report.failed > 0:
            print("\nFailed files:")
            for result in self.results:
                if result.status == MigrationStatus.FAILED:
                    print(f"  - {result.source}")
                    for error in result.errors[:3]:  # Show first 3 errors
                        print(f"    • {error}")

        print("=" * 70 + "\n")

    def print_progress(
        self,
        current: int,
        total: int,
        source_file: str,
        validation: ReportValidation | None = None,
        status: str = "Processing"
    ):
        """
        Print progress information to console.

        Args:
            current: Current file number (1-indexed)
            total: Total number of files
            source_file: Source file name
            validation: Optional validation results
            status: Status message
        """
        print(f"\n[{current}/{total}] {source_file}")
        print(f"       +-- {status}...")

        if validation:
            for check in validation.checks:
                status_symbol = "[OK]" if check.passed else "[FAIL]"
                status_label = check.status.value

                print(f"       |  +-- {check.check_name}: {status_symbol} {status_label}")

                # Show first error/warning if present
                if check.errors:
                    print(f"       |  |  +-- {check.errors[0]}")
                elif check.warnings:
                    print(f"       |  |  +-- WARNING: {check.warnings[0]}")


class ConsoleProgressTracker:
    """
    Helper class for tracking and displaying migration progress.
    """

    def __init__(self, total_files: int):
        """
        Initialize progress tracker.

        Args:
            total_files: Total number of files to process
        """
        self.total_files = total_files
        self.current_file = 0

    def start_file(self, filename: str):
        """
        Mark the start of processing a file.

        Args:
            filename: Name of the file being processed
        """
        self.current_file += 1
        print(f"\n[{self.current_file}/{self.total_files}] {filename}")

    def update_status(self, message: str, indent: int = 1):
        """
        Update status with a message.

        Args:
            message: Status message
            indent: Indentation level
        """
        prefix = "       " + ("|  " * (indent - 1)) + "+-- "
        print(f"{prefix}{message}")

    def show_validation(self, validation: ReportValidation):
        """
        Show validation results.

        Args:
            validation: ReportValidation object
        """
        print("       +-- Validating...")

        for check in validation.checks:
            status_symbol = "[OK]" if check.passed else "[FAIL]"

            print(f"       |  +-- {check.check_name}: {status_symbol}")

            if check.errors:
                for error in check.errors[:2]:  # Show first 2 errors
                    print(f"       |  |  +-- {error}")
            elif check.warnings:
                for warning in check.warnings[:1]:  # Show first warning
                    print(f"       |  |  +-- WARNING: {warning}")

    def finish_file(self, status: MigrationStatus, output_file: str | None = None):
        """
        Mark the completion of processing a file.

        Args:
            status: Final migration status
            output_file: Output file name if successful
        """
        status_symbol = "[OK]" if status == MigrationStatus.SUCCESS else "[FAIL]"
        status_msg = f"Status: {status.value}"

        if output_file:
            status_msg += f" → {output_file}"

        print(f"       +-- {status_symbol} {status_msg}")


def create_reporter() -> MigrationReporter:
    """
    Convenience function to create a migration reporter.

    Returns:
        MigrationReporter instance
    """
    return MigrationReporter()

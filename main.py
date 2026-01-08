"""
Logi to RDL Migration Tool - Main Entry Point

This script orchestrates the complete migration pipeline from Logi Analytics (.lgx)
reports to Power BI Paginated Reports (.rdl) format.

The migration process consists of 4 phases:
1. Extraction: Parse .lgx files and extract components
2. Translation: Use Claude API to convert to RDL format
3. Validation: Verify integrity and completeness
4. Reporting: Generate migration reports and statistics

Usage:
    python main.py [options]

Examples:
    python main.py                                  # Process all .lgx files
    python main.py --file report.lgx                # Process single file
    python main.py --dry-run                        # Extract only, no API calls
    python main.py --verbose                        # Detailed logging
"""
import argparse
import sys
import logging
import time
from pathlib import Path
from datetime import datetime
import io

# Force UTF-8 encoding for Windows console
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

from src.config import ConfigLoader
from src.extractor import LogiExtractor
from src.translator import LogiToRDLTranslator, TranslationError
from src.validator import RDLValidator
from src.reporter import MigrationReporter, ConsoleProgressTracker
from src.models import MigrationStatus, ReportValidation, ValidationResult


def setup_logging(config):
    """
    Setup logging configuration.

    Args:
        config: Configuration object
    """
    log_level = getattr(logging, config.logging.level.upper(), logging.INFO)

    # Configure root logger
    handlers = []

    # Console handler
    if config.logging.console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(log_level)
        console_formatter = logging.Formatter(
            '%(levelname)s: %(message)s'
        )
        console_handler.setFormatter(console_formatter)
        handlers.append(console_handler)

    # File handler
    if config.logging.file:
        log_path = Path(config.logging.file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding='utf-8')
        file_handler.setLevel(log_level)
        file_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        file_handler.setFormatter(file_formatter)
        handlers.append(file_handler)

    # Configure root logger
    logging.basicConfig(
        level=log_level,
        handlers=handlers
    )


def get_lgx_files(config, specific_file=None):
    """
    Get list of .lgx files to process.

    Args:
        config: Configuration object
        specific_file: Optional specific file to process

    Returns:
        List of Path objects for .lgx files
    """
    if specific_file:
        # Process specific file
        file_path = Path(specific_file)
        if not file_path.exists():
            # Try in input directory
            file_path = Path(config.input_directory) / specific_file

        if not file_path.exists():
            logging.error(f"File not found: {specific_file}")
            return []

        return [file_path]

    # Get all .lgx files from input directory
    input_dir = Path(config.input_directory)
    if not input_dir.exists():
        logging.error(f"Input directory not found: {input_dir}")
        return []

    lgx_files = list(input_dir.glob("*.lgx"))

    if not lgx_files:
        logging.warning(f"No .lgx files found in {input_dir}")

    return sorted(lgx_files)


def process_file(
    lgx_file,
    extractor,
    translator,
    validator,
    reporter,
    progress_tracker,
    config,
    dry_run=False,
    skip_validation=False
):
    """
    Process a single .lgx file through all migration phases.

    Args:
        lgx_file: Path to .lgx file
        extractor: LogiExtractor instance
        translator: LogiToRDLTranslator instance
        validator: RDLValidator instance
        reporter: MigrationReporter instance
        progress_tracker: ConsoleProgressTracker instance
        config: Configuration object
        dry_run: If True, skip translation (extract only)
        skip_validation: If True, skip validation checks

    Returns:
        True if successful, False otherwise
    """
    start_time = time.time()
    source_file = lgx_file.name

    # Start progress tracking
    progress_tracker.start_file(source_file)

    try:
        # Phase 1: Extraction
        progress_tracker.update_status("Extracting...")
        extracted_report = extractor.extract_from_file(str(lgx_file))

        progress_tracker.update_status(
            f"✓ ({len(extracted_report.queries)} queries, "
            f"{len(extracted_report.parameters)} params, "
            f"{len(extracted_report.visuals)} visuals)"
        )

        # Dry run mode: stop after extraction
        if dry_run:
            progress_tracker.update_status("Dry run - skipping translation")
            progress_tracker.finish_file(MigrationStatus.SUCCESS, None)

            # Add to report with no validation
            validation = ReportValidation(
                source_file=source_file,
                output_file=None,
                checks=[]
            )
            reporter.add_result(
                source_file=source_file,
                output_file=None,
                validation=validation,
                api_tokens_used=0,
                processing_time_ms=int((time.time() - start_time) * 1000),
                extracted_report=extracted_report
            )
            return True

        # Phase 2: Translation
        progress_tracker.update_status("Translating...")

        try:
            rdl_content, tokens_used = translator.translate(extracted_report)
            progress_tracker.update_status(
                f"✓ ({tokens_used} tokens, "
                f"{(time.time() - start_time):.1f}s)"
            )
        except TranslationError as e:
            logging.error(f"Translation failed for {source_file}: {e}")
            reporter.add_failed_result(
                source_file=source_file,
                error_message=f"Translation failed: {e}",
                processing_time_ms=int((time.time() - start_time) * 1000)
            )
            progress_tracker.finish_file(MigrationStatus.FAILED, None)
            return False

        # Determine output file path
        output_file = Path(config.output_directory) / lgx_file.with_suffix('.rdl').name

        # Phase 3: Validation
        if skip_validation:
            progress_tracker.update_status("Skipping validation (--skip-validation)")

            # Create minimal validation result
            validation = ReportValidation(
                source_file=source_file,
                output_file=output_file.name,
                checks=[
                    ValidationResult(
                        check_name="validation_skipped",
                        passed=True,
                        warnings=["Validation was skipped"]
                    )
                ]
            )
        else:
            validation = validator.validate(
                rdl_content=rdl_content,
                extracted_report=extracted_report,
                output_file=output_file.name
            )

            # Show validation results
            progress_tracker.show_validation(validation)

        # Check if validation passed
        processing_time_ms = int((time.time() - start_time) * 1000)

        if not skip_validation and validation.has_critical_errors:
            # Critical errors - save to debug folder for inspection
            debug_dir = Path(config.output_directory) / "debug"
            debug_dir.mkdir(exist_ok=True)
            debug_file = debug_dir / lgx_file.with_suffix('.rdl').name
            with open(debug_file, "w", encoding="utf-8") as f:
                f.write(rdl_content)
            logging.error(f"Validation failed for {source_file} - saved to debug folder: {debug_file}")

            reporter.add_result(
                source_file=source_file,
                output_file=None,
                validation=validation,
                api_tokens_used=tokens_used,
                processing_time_ms=processing_time_ms,
                extracted_report=extracted_report
            )
            progress_tracker.finish_file(MigrationStatus.FAILED, None)
            return False

        # Phase 4: Save output file
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(rdl_content)

        # Add to report
        reporter.add_result(
            source_file=source_file,
            output_file=output_file.name,
            validation=validation,
            api_tokens_used=tokens_used,
            processing_time_ms=processing_time_ms,
            extracted_report=extracted_report
        )

        # Determine final status
        if any(check.warnings for check in validation.checks):
            status = MigrationStatus.WARNING
        else:
            status = MigrationStatus.SUCCESS

        progress_tracker.finish_file(status, output_file.name)
        return True

    except Exception as e:
        logging.exception(f"Unexpected error processing {source_file}")
        reporter.add_failed_result(
            source_file=source_file,
            error_message=f"Unexpected error: {e}",
            processing_time_ms=int((time.time() - start_time) * 1000)
        )
        progress_tracker.finish_file(MigrationStatus.FAILED, None)
        return False


def main():
    """Main entry point for the migration tool."""
    # Parse command line arguments
    parser = argparse.ArgumentParser(
        description='Migrate Logi Analytics reports (.lgx) to Power BI Paginated Reports (.rdl)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py                              Process all .lgx files in input directory
  python main.py --file report.lgx            Process a specific file
  python main.py --dry-run                    Extract components only (no API calls)
  python main.py --skip-validation            Skip validation checks (not recommended)
  python main.py --verbose                    Enable verbose logging
        """
    )

    parser.add_argument(
        '--file',
        type=str,
        help='Specific .lgx file to process (instead of all files)'
    )

    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Extract and validate only, no API calls (no translation)'
    )

    parser.add_argument(
        '--skip-validation',
        action='store_true',
        help='Skip validation checks (not recommended)'
    )

    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging (DEBUG level)'
    )

    args = parser.parse_args()

    # Load configuration
    try:
        config_loader = ConfigLoader()
        config = config_loader.load()
    except FileNotFoundError as e:
        print(f"ERROR: {e}")
        print("Please ensure config.yaml exists in the current directory.")
        return 1
    except ValueError as e:
        print(f"ERROR: {e}")
        print("Please set ANTHROPIC_API_KEY in .env file or environment variable.")
        return 1
    except Exception as e:
        print(f"ERROR: Failed to load configuration: {e}")
        return 1

    # Override log level if verbose
    if args.verbose:
        config.logging.level = "DEBUG"

    # Setup logging
    setup_logging(config)

    logger = logging.getLogger(__name__)
    logger.info("=" * 70)
    logger.info("Logi to RDL Migration Tool")
    logger.info("=" * 70)

    # Display configuration
    logger.info(f"Input directory:  {config.input_directory}")
    logger.info(f"Output directory: {config.output_directory}")
    logger.info(f"API Model:        {config.api.model}")

    if args.dry_run:
        logger.info("Mode:             DRY RUN (no API calls)")

    if args.skip_validation:
        logger.warning("WARNING: Validation checks are disabled!")

    # Get list of files to process
    lgx_files = get_lgx_files(config, args.file)

    if not lgx_files:
        logger.error("No files to process. Exiting.")
        return 1

    logger.info(f"Found {len(lgx_files)} file(s) to process")
    logger.info("=" * 70)

    # Initialize components
    extractor = LogiExtractor()
    translator = LogiToRDLTranslator(config) if not args.dry_run else None
    validator = RDLValidator(config)
    reporter = MigrationReporter()
    progress_tracker = ConsoleProgressTracker(total_files=len(lgx_files))

    # Process each file
    success_count = 0

    for lgx_file in lgx_files:
        success = process_file(
            lgx_file=lgx_file,
            extractor=extractor,
            translator=translator,
            validator=validator,
            reporter=reporter,
            progress_tracker=progress_tracker,
            config=config,
            dry_run=args.dry_run,
            skip_validation=args.skip_validation
        )

        if success:
            success_count += 1

    # Generate and save final report
    logger.info("\n" + "=" * 70)
    logger.info("Generating final report...")

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    report_filename = f"migration_report_{timestamp}.json"
    report_path = Path(config.reports_directory) / report_filename

    reporter.save_report(str(report_path))

    # Print console summary
    reporter.print_console_summary()

    # Exit with appropriate code
    if success_count == len(lgx_files):
        logger.info("Migration completed successfully!")
        return 0
    elif success_count > 0:
        logger.warning(
            f"Migration completed with failures: "
            f"{success_count}/{len(lgx_files)} succeeded"
        )
        return 2
    else:
        logger.error("Migration failed for all files!")
        return 1


if __name__ == "__main__":
    sys.exit(main())

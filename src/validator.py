"""
Module to validate generated .rdl files.

This module implements Phase 3 of the migration pipeline: validating the
generated RDL content to ensure integrity and compliance with requirements.
"""
import re
import logging
from lxml import etree
from pathlib import Path
from typing import List, Optional

from .models import (
    ExtractedReport,
    Query,
    Parameter,
    DataSource,
    VisualComponent,
    ValidationResult,
    ReportValidation
)
from .config import Config


logger = logging.getLogger(__name__)


class RDLValidator:
    """
    Validates RDL XML content against original Logi components.

    Performs multiple validation checks to ensure:
    - Valid XML schema
    - SQL integrity (exact match)
    - Parameter completeness
    - Data source presence
    - Visual component count
    """

    def __init__(self, config: Config):
        """
        Initialize the validator with configuration.

        Args:
            config: Configuration object containing validation settings
        """
        self.config = config
        self.rdl_namespace = {
            "rdl": "http://schemas.microsoft.com/sqlserver/reporting/2016/01/reportdefinition",
            "rd": "http://schemas.microsoft.com/SQLServer/reporting/reportdesigner"
        }

    def validate(
        self,
        rdl_content: str,
        extracted_report: ExtractedReport,
        output_file: Optional[str] = None
    ) -> ReportValidation:
        """
        Perform all validation checks on RDL content.

        Args:
            rdl_content: Generated RDL XML content
            extracted_report: Original extracted report data
            output_file: Optional output file path

        Returns:
            ReportValidation object with all check results
        """
        logger.info(f"Validating {extracted_report.source_file}")

        checks = []

        # Check 1: XML Schema Validation
        schema_check = self.validate_xml_schema(rdl_content)
        checks.append(schema_check)

        # If XML is invalid, skip remaining checks
        if not schema_check.passed:
            logger.error("XML schema validation failed, skipping remaining checks")
            return ReportValidation(
                source_file=extracted_report.source_file,
                output_file=output_file,
                checks=checks
            )

        # Parse RDL for subsequent checks
        try:
            rdl_tree = etree.fromstring(rdl_content.encode("utf-8"))
        except etree.XMLSyntaxError as e:
            logger.error(f"Failed to parse RDL XML: {e}")
            return ReportValidation(
                source_file=extracted_report.source_file,
                output_file=output_file,
                checks=checks
            )

        # Check 2: SQL Integrity
        sql_check = self.validate_sql_integrity(
            extracted_report.queries,
            rdl_tree
        )
        checks.append(sql_check)

        # Check 3: Parameters
        params_check = self.validate_parameters(
            extracted_report.parameters,
            rdl_tree
        )
        checks.append(params_check)

        # Check 4: Data Sources
        ds_check = self.validate_datasources(
            extracted_report.data_sources,
            rdl_tree
        )
        checks.append(ds_check)

        # Check 5: Visual Components
        visuals_check = self.validate_visual_count(
            extracted_report.visuals,
            rdl_tree
        )
        checks.append(visuals_check)

        # Log summary
        passed_count = sum(1 for check in checks if check.passed)
        logger.info(
            f"Validation complete: {passed_count}/{len(checks)} checks passed"
        )

        return ReportValidation(
            source_file=extracted_report.source_file,
            output_file=output_file,
            checks=checks
        )

    def validate_xml_schema(self, rdl_content: str) -> ValidationResult:
        """
        Validate RDL against XML schema requirements.

        Checks:
        - Well-formed XML
        - Correct namespace declarations
        - Required elements present (Report, Body, DataSources, DataSets)

        Args:
            rdl_content: RDL XML content

        Returns:
            ValidationResult for schema check
        """
        errors = []
        warnings = []

        try:
            # Parse XML
            tree = etree.fromstring(rdl_content.encode("utf-8"))

            # Check namespace
            if tree.tag != "{http://schemas.microsoft.com/sqlserver/reporting/2016/01/reportdefinition}Report":
                errors.append(
                    "Missing or incorrect Report namespace. "
                    "Expected: http://schemas.microsoft.com/sqlserver/reporting/2016/01/reportdefinition"
                )

            # Check for required elements
            ns = self.rdl_namespace

            # Check for ReportSections (RDL 2016 structure)
            report_sections = tree.find("rdl:ReportSections", ns)
            if report_sections is None:
                errors.append(
                    "Missing required element: ReportSections. "
                    "In RDL 2016, Body must be inside ReportSections/ReportSection"
                )
            else:
                # Check for ReportSection inside ReportSections
                report_section = report_sections.find("rdl:ReportSection", ns)
                if report_section is None:
                    errors.append("Missing required element: ReportSection inside ReportSections")
                else:
                    # Check for Body inside ReportSection
                    body = report_section.find("rdl:Body", ns)
                    if body is None:
                        errors.append("Missing required element: Body inside ReportSection")

            # Check for Body directly under Report (wrong structure)
            direct_body = tree.find("rdl:Body", ns)
            if direct_body is not None and report_sections is None:
                errors.append(
                    "Invalid structure: Body is directly under Report. "
                    "In RDL 2016, Body must be inside ReportSections/ReportSection/Body"
                )

            # Check for DataSources element
            datasources = tree.find("rdl:DataSources", ns)
            if datasources is None:
                warnings.append("No DataSources element found")

            # Check for DataSets element
            datasets = tree.find("rdl:DataSets", ns)
            if datasets is None:
                warnings.append("No DataSets element found")

            # Check for XML declaration
            if not rdl_content.strip().startswith("<?xml"):
                warnings.append("Missing XML declaration")

        except etree.XMLSyntaxError as e:
            errors.append(f"XML parsing error: {e}")

        passed = len(errors) == 0

        return ValidationResult(
            check_name="xml_schema",
            passed=passed,
            errors=errors,
            warnings=warnings
        )

    def validate_sql_integrity(
        self,
        original_queries: List[Query],
        rdl_tree: etree.Element
    ) -> ValidationResult:
        """
        Ensure ALL SQL queries are preserved exactly.

        Process:
        1. Extract CommandText from each DataSet in .rdl
        2. Normalize whitespace in both original and extracted
        3. Compare character-by-character
        4. Flag ANY differences as errors

        Args:
            original_queries: List of original Query objects
            rdl_tree: Parsed RDL XML tree

        Returns:
            ValidationResult for SQL integrity check
        """
        errors = []
        warnings = []

        ns = self.rdl_namespace

        # Extract all CommandText elements from RDL
        datasets = rdl_tree.findall(".//rdl:DataSet", ns)

        if len(datasets) == 0 and len(original_queries) > 0:
            errors.append(
                f"No DataSets found in RDL, but {len(original_queries)} queries expected"
            )
            return ValidationResult(
                check_name="sql_integrity",
                passed=False,
                errors=errors,
                warnings=warnings
            )

        # Create mapping of query IDs to SQL
        rdl_queries = {}
        for dataset in datasets:
            # Name can be an attribute or a child element
            query_name = dataset.get("Name")
            if not query_name:
                name_elem = dataset.find("rdl:Name", ns)
                if name_elem is not None:
                    query_name = name_elem.text

            query_elem = dataset.find("rdl:Query", ns)

            if query_name and query_elem is not None:
                cmd_text_elem = query_elem.find("rdl:CommandText", ns)
                if cmd_text_elem is not None and cmd_text_elem.text:
                    rdl_queries[query_name] = cmd_text_elem.text

        # Check each original query
        for original_query in original_queries:
            if original_query.id not in rdl_queries:
                errors.append(
                    f"Query '{original_query.id}' not found in RDL DataSets"
                )
                continue

            # Normalize and compare SQL
            original_sql = self._normalize_sql(original_query.sql_source)
            rdl_sql = self._normalize_sql(rdl_queries[original_query.id])

            if original_sql != rdl_sql:
                errors.append(
                    f"SQL mismatch in dataset '{original_query.id}': "
                    f"Original and RDL SQL do not match exactly"
                )

                # Log details at debug level
                logger.debug(f"Original SQL:\n{original_sql}")
                logger.debug(f"RDL SQL:\n{rdl_sql}")

        # Check for extra queries in RDL
        original_ids = {q.id for q in original_queries}
        extra_queries = set(rdl_queries.keys()) - original_ids
        if extra_queries:
            warnings.append(
                f"Extra queries found in RDL: {', '.join(extra_queries)}"
            )

        passed = len(errors) == 0

        return ValidationResult(
            check_name="sql_integrity",
            passed=passed,
            errors=errors,
            warnings=warnings
        )

    def _normalize_sql(self, sql: str) -> str:
        """
        Normalize SQL for comparison.

        - Trim whitespace
        - Normalize line endings
        - Collapse multiple spaces
        - Remove leading/trailing whitespace from each line

        Args:
            sql: SQL query text

        Returns:
            Normalized SQL string
        """
        if not sql:
            return ""

        # Decode HTML entities (common in Logi XML)
        import html
        sql = html.unescape(sql)

        # Convert Logi parameter syntax to RDL parameter syntax
        # @Request.paramName~ -> @paramName
        sql = re.sub(r'@Request\.(\w+)~', r'@\1', sql)

        # Convert Logi data references (though these shouldn't be in SQL)
        # @Data.columnName~ -> columnName (though this is less common in SQL)
        sql = re.sub(r'@Data\.(\w+)~', r'\1', sql)

        # Normalize line endings
        sql = sql.replace("\r\n", "\n")

        # Split into lines and strip each
        lines = [line.strip() for line in sql.split("\n")]

        # Remove empty lines
        lines = [line for line in lines if line]

        # Join with single space
        normalized = " ".join(lines)

        # Collapse multiple spaces
        normalized = re.sub(r"\s+", " ", normalized)

        return normalized.strip()

    def validate_parameters(
        self,
        original_params: List[Parameter],
        rdl_tree: etree.Element
    ) -> ValidationResult:
        """
        Ensure all parameters exist in output.

        Checks:
        - Every original parameter has a ReportParameter in .rdl
        - Parameter names match exactly
        - Data types are compatible
        - No extra parameters were added

        Args:
            original_params: List of original Parameter objects
            rdl_tree: Parsed RDL XML tree

        Returns:
            ValidationResult for parameters check
        """
        errors = []
        warnings = []

        ns = self.rdl_namespace

        # Extract all ReportParameter elements
        report_params_elem = rdl_tree.find("rdl:ReportParameters", ns)

        if report_params_elem is None:
            if len(original_params) > 0:
                errors.append(
                    f"No ReportParameters element found, but {len(original_params)} parameters expected"
                )
            return ValidationResult(
                check_name="parameters",
                passed=len(errors) == 0,
                errors=errors,
                warnings=warnings
            )

        # Get all parameter names from RDL
        rdl_param_names = set()
        rdl_params = {}
        for param_elem in report_params_elem.findall("rdl:ReportParameter", ns):
            name_attr = param_elem.get("Name")
            if name_attr:
                rdl_param_names.add(name_attr)

                # Extract data type
                data_type_elem = param_elem.find("rdl:DataType", ns)
                data_type = data_type_elem.text if data_type_elem is not None else None
                rdl_params[name_attr] = data_type

        # Check each original parameter
        original_param_names = {p.name for p in original_params}

        for param in original_params:
            if param.name not in rdl_param_names:
                errors.append(f"Missing parameter: {param.name}")
            else:
                # Check data type compatibility (if available)
                rdl_type = rdl_params.get(param.name)
                if rdl_type and not self._are_types_compatible(param.data_type, rdl_type):
                    warnings.append(
                        f"Parameter '{param.name}' type mismatch: "
                        f"Original={param.data_type}, RDL={rdl_type}"
                    )

        # Check for extra parameters
        extra_params = rdl_param_names - original_param_names
        if extra_params:
            errors.append(
                f"Extra parameters found in RDL: {', '.join(extra_params)}"
            )

        passed = len(errors) == 0

        return ValidationResult(
            check_name="parameters",
            passed=passed,
            errors=errors,
            warnings=warnings
        )

    def _are_types_compatible(self, logi_type: str, rdl_type: str) -> bool:
        """
        Check if Logi and RDL data types are compatible.

        Args:
            logi_type: Logi data type (DateTime, Number, Text)
            rdl_type: RDL data type (DateTime, Integer, String, etc.)

        Returns:
            True if compatible, False otherwise
        """
        type_mapping = {
            "DateTime": ["DateTime"],
            "Number": ["Integer", "Float", "Decimal"],
            "Text": ["String"]
        }

        compatible_types = type_mapping.get(logi_type, [])
        return rdl_type in compatible_types

    def validate_datasources(
        self,
        original_ds: List[DataSource],
        rdl_tree: etree.Element
    ) -> ValidationResult:
        """
        Ensure all data sources are declared.

        Checks:
        - Every ConnectionID has a corresponding DataSource
        - DataSet references valid DataSourceName

        Args:
            original_ds: List of original DataSource objects
            rdl_tree: Parsed RDL XML tree

        Returns:
            ValidationResult for data sources check
        """
        errors = []
        warnings = []

        ns = self.rdl_namespace

        # Extract all DataSource elements
        datasources_elem = rdl_tree.find("rdl:DataSources", ns)

        if datasources_elem is None:
            if len(original_ds) > 0:
                errors.append(
                    f"No DataSources element found, but {len(original_ds)} data sources expected"
                )
            return ValidationResult(
                check_name="datasources",
                passed=len(errors) == 0,
                errors=errors,
                warnings=warnings
            )

        # Get all data source names from RDL
        rdl_ds_names = set()
        for ds_elem in datasources_elem.findall("rdl:DataSource", ns):
            # Name can be an attribute or a child element
            ds_name = ds_elem.get("Name")
            if not ds_name:
                name_elem = ds_elem.find("rdl:Name", ns)
                if name_elem is not None and name_elem.text:
                    ds_name = name_elem.text
            if ds_name:
                rdl_ds_names.add(ds_name)

        # Check each original data source
        original_ds_ids = {ds.connection_id for ds in original_ds}

        for ds in original_ds:
            if ds.connection_id not in rdl_ds_names:
                errors.append(f"Missing data source: {ds.connection_id}")

        # Check for extra data sources
        extra_ds = rdl_ds_names - original_ds_ids
        if extra_ds:
            warnings.append(
                f"Extra data sources found in RDL: {', '.join(extra_ds)}"
            )

        # Verify DataSet references
        datasets = rdl_tree.findall(".//rdl:DataSet", ns)
        for dataset in datasets:
            query_elem = dataset.find("rdl:Query", ns)
            if query_elem is not None:
                ds_name_elem = query_elem.find("rdl:DataSourceName", ns)
                if ds_name_elem is not None and ds_name_elem.text:
                    if ds_name_elem.text not in rdl_ds_names:
                        errors.append(
                            f"DataSet references undefined DataSource: {ds_name_elem.text}"
                        )

        passed = len(errors) == 0

        return ValidationResult(
            check_name="datasources",
            passed=passed,
            errors=errors,
            warnings=warnings
        )

    def validate_visual_count(
        self,
        original_visuals: List[VisualComponent],
        rdl_tree: etree.Element
    ) -> ValidationResult:
        """
        Ensure visual components are not added or removed.

        Checks:
        - Count of Chart matches original chart count
        - Count of Tablix matches original table count
        - No unexpected visual elements added

        Args:
            original_visuals: List of original VisualComponent objects
            rdl_tree: Parsed RDL XML tree

        Returns:
            ValidationResult for visual components check
        """
        errors = []
        warnings = []

        ns = self.rdl_namespace

        # Count original visuals by type
        original_counts = {
            "Chart": 0,
            "DataTable": 0,
            "Label": 0
        }

        for visual in original_visuals:
            if visual.component_type in original_counts:
                original_counts[visual.component_type] += 1

        # Count RDL visuals - Body can be in ReportSections/ReportSection/Body (RDL 2016)
        # or directly under Report (older format)
        body_elem = rdl_tree.find(".//rdl:ReportSections/rdl:ReportSection/rdl:Body", ns)
        if body_elem is None:
            # Fallback to older format
            body_elem = rdl_tree.find("rdl:Body", ns)
        if body_elem is None:
            errors.append("No Body element found in RDL (checked both RDL 2016 and older formats)")
            return ValidationResult(
                check_name="visuals",
                passed=False,
                errors=errors,
                warnings=warnings
            )

        report_items = body_elem.find("rdl:ReportItems", ns)
        if report_items is None:
            if len(original_visuals) > 0:
                errors.append(
                    f"No ReportItems found, but {len(original_visuals)} visuals expected"
                )
            return ValidationResult(
                check_name="visuals",
                passed=len(errors) == 0,
                errors=errors,
                warnings=warnings
            )

        # Count Charts
        chart_count = len(report_items.findall("rdl:Chart", ns))
        if chart_count != original_counts["Chart"]:
            if self.config.validation.fail_on_extra_visuals:
                errors.append(
                    f"Chart count mismatch: Expected {original_counts['Chart']}, found {chart_count}"
                )
            else:
                warnings.append(
                    f"Chart count mismatch: Expected {original_counts['Chart']}, found {chart_count}"
                )

        # Count Tablixes (DataTables)
        tablix_count = len(report_items.findall("rdl:Tablix", ns))
        if tablix_count != original_counts["DataTable"]:
            if self.config.validation.fail_on_extra_visuals:
                errors.append(
                    f"Tablix count mismatch: Expected {original_counts['DataTable']}, found {tablix_count}"
                )
            else:
                warnings.append(
                    f"Tablix count mismatch: Expected {original_counts['DataTable']}, found {tablix_count}"
                )

        # Count Textboxes (Labels)
        textbox_count = len(report_items.findall("rdl:Textbox", ns))
        expected_textbox_count = original_counts["Label"]

        # Note: Textboxes are common in RDL, so we only warn if significantly different
        if textbox_count < expected_textbox_count:
            warnings.append(
                f"Textbox count lower than expected: Expected at least {expected_textbox_count}, found {textbox_count}"
            )

        passed = len(errors) == 0

        return ValidationResult(
            check_name="visuals",
            passed=passed,
            errors=errors,
            warnings=warnings
        )


def validate_rdl(
    rdl_content: str,
    extracted_report: ExtractedReport,
    config: Config,
    output_file: Optional[str] = None
) -> ReportValidation:
    """
    Convenience function to validate RDL content.

    Args:
        rdl_content: Generated RDL XML content
        extracted_report: Original extracted report data
        config: Configuration object
        output_file: Optional output file path

    Returns:
        ReportValidation object
    """
    validator = RDLValidator(config)
    return validator.validate(rdl_content, extracted_report, output_file)

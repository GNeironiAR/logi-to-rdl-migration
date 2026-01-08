"""
Module to extract components from .lgx files using lxml.

This module implements Phase 1 of the migration pipeline: parsing Logi Analytics
reports and extracting all components (queries, parameters, data sources, visuals)
into a structured format.
"""
from lxml import etree
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Set, Optional
import re
import logging

from .models import (
    DataSource,
    Parameter,
    Query,
    VisualComponent,
    ReportMetadata,
    ExtractedReport
)


logger = logging.getLogger(__name__)


class LogiExtractor:
    """
    Extracts components from Logi Analytics .lgx files.

    The extractor parses XML structure and identifies:
    - Data sources (connection IDs)
    - Parameters (DefaultRequestParams)
    - SQL queries (DataLayer Type="SQL")
    - Visual components (Charts, DataTables, Labels)
    - Report metadata
    """

    def __init__(self):
        """Initialize the Logi extractor."""
        self.namespaces = {}

    def extract_from_file(self, lgx_file_path: str) -> ExtractedReport:
        """
        Extract all components from a .lgx file.

        Args:
            lgx_file_path: Path to the .lgx file

        Returns:
            ExtractedReport object containing all extracted components

        Raises:
            FileNotFoundError: If the file doesn't exist
            etree.XMLSyntaxError: If the XML is malformed
        """
        file_path = Path(lgx_file_path)

        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {lgx_file_path}")

        logger.info(f"Extracting components from {file_path.name}")

        # Parse XML
        tree = etree.parse(str(file_path))
        root = tree.getroot()

        # Extract all components
        metadata = self._extract_metadata(root, file_path.stem)
        data_sources = self._extract_data_sources(root)
        parameters = self._extract_parameters(root)
        queries = self._extract_queries(root)
        visuals = self._extract_visuals(root)

        # Create extraction timestamp
        timestamp = datetime.utcnow().isoformat() + "Z"

        logger.info(
            f"Extracted: {len(queries)} queries, {len(parameters)} params, "
            f"{len(visuals)} visuals, {len(data_sources)} data sources"
        )

        return ExtractedReport(
            source_file=file_path.name,
            extraction_timestamp=timestamp,
            metadata=metadata,
            data_sources=data_sources,
            parameters=parameters,
            queries=queries,
            visuals=visuals
        )

    def _extract_metadata(self, root: etree.Element, default_id: str) -> ReportMetadata:
        """
        Extract report metadata from the root element.

        Args:
            root: Root XML element
            default_id: Default report ID if not found

        Returns:
            ReportMetadata object
        """
        # Look for report ID in root attributes
        report_id = root.get("ID", default_id)

        # Look for Caption attribute
        caption = root.get("Caption", report_id)

        # Look for Description in various possible locations
        description = ""
        desc_elem = root.find(".//Description")
        if desc_elem is not None and desc_elem.text:
            description = desc_elem.text.strip()

        return ReportMetadata(
            report_id=report_id,
            caption=caption,
            description=description
        )

    def _extract_data_sources(self, root: etree.Element) -> List[DataSource]:
        """
        Extract all unique data source connection IDs.

        Args:
            root: Root XML element

        Returns:
            List of DataSource objects
        """
        connection_ids: Set[str] = set()

        # Find all elements with ConnectionID attribute
        for elem in root.iter():
            conn_id = elem.get("ConnectionID")
            if conn_id:
                connection_ids.add(conn_id)

        return [DataSource(connection_id=conn_id) for conn_id in sorted(connection_ids)]

    def _extract_parameters(self, root: etree.Element) -> List[Parameter]:
        """
        Extract parameters from DefaultRequestParams and InputHidden elements.

        Args:
            root: Root XML element

        Returns:
            List of Parameter objects
        """
        parameters = []
        param_names_seen = set()

        # Method 1: Find DefaultRequestParams element (classic style)
        params_elem = root.find(".//DefaultRequestParams")
        if params_elem is not None:
            # Each attribute in DefaultRequestParams is a parameter
            for attr_name, attr_value in params_elem.attrib.items():
                if attr_name not in param_names_seen:
                    data_type = self._infer_data_type(attr_value)
                    parameters.append(Parameter(
                        name=attr_name,
                        default_value=attr_value,
                        data_type=data_type
                    ))
                    param_names_seen.add(attr_name)

        # Method 2: Find InputHidden elements with @Request references
        for input_elem in root.xpath('.//InputHidden'):
            param_id = input_elem.get("ID", "")
            default_value = input_elem.get("DefaultValue", "")

            # Check if this is a request parameter reference
            if param_id and "@Request." in default_value:
                if param_id not in param_names_seen:
                    data_type = self._infer_data_type(default_value)
                    parameters.append(Parameter(
                        name=param_id,
                        default_value=default_value,
                        data_type=data_type
                    ))
                    param_names_seen.add(param_id)

        return parameters

    def _infer_data_type(self, default_value: str) -> str:
        """
        Infer parameter data type from default value.

        Args:
            default_value: Parameter default value

        Returns:
            Data type: "DateTime", "Number", or "Text"
        """
        # Check for date-related patterns
        if any(pattern in default_value.lower() for pattern in [
            "date", "today", "quarter", "month", "year"
        ]):
            return "DateTime"

        # Check if it's a number
        try:
            float(default_value.replace(",", ""))
            return "Number"
        except ValueError:
            pass

        return "Text"

    def _extract_queries(self, root: etree.Element) -> List[Query]:
        """
        Extract SQL queries from DataLayer elements.

        Args:
            root: Root XML element

        Returns:
            List of Query objects
        """
        queries = []

        # Find all DataLayer elements with Type="SQL"
        for datalayer in root.xpath('.//DataLayer[@Type="SQL"]'):
            query_id = datalayer.get("ID", "")
            if not query_id:
                continue

            connection_id = datalayer.get("ConnectionID", "")

            # Extract SQL source - can be in Source attribute or SqlStatement element
            sql_source = datalayer.get("Source", "")
            if not sql_source:
                source_elem = datalayer.find(".//SqlStatement")
                if source_elem is not None and source_elem.text:
                    sql_source = source_elem.text.strip()

            if not sql_source:
                continue  # Skip DataLayers without SQL

            # Extract parameters used in SQL
            parameters_used = self._extract_parameters_from_sql(sql_source)

            queries.append(Query(
                id=query_id,
                connection_id=connection_id,
                sql_source=sql_source,
                parameters_used=parameters_used
            ))

        return queries

    def _extract_parameters_from_sql(self, sql: str) -> List[str]:
        """
        Extract parameter references from SQL query.

        Looks for patterns like @Request.paramName~

        Args:
            sql: SQL query text

        Returns:
            List of parameter names
        """
        if not sql:
            return []

        # Pattern: @Request.paramName~
        pattern = r'@Request\.(\w+)~'
        matches = re.findall(pattern, sql)

        # Return unique parameter names
        return sorted(list(set(matches)))

    def _extract_visuals(self, root: etree.Element) -> List[VisualComponent]:
        """
        Extract visual components (Charts, DataTables, Labels).

        Args:
            root: Root XML element

        Returns:
            List of VisualComponent objects
        """
        visuals = []

        # Extract Charts
        visuals.extend(self._extract_charts(root))

        # Extract DataTables
        visuals.extend(self._extract_datatables(root))

        # Extract Labels
        visuals.extend(self._extract_labels(root))

        return visuals

    def _extract_charts(self, root: etree.Element) -> List[VisualComponent]:
        """
        Extract Chart components.

        Args:
            root: Root XML element

        Returns:
            List of VisualComponent objects for charts
        """
        charts = []

        for chart_elem in root.xpath('.//ChartCanvas'):
            component_id = chart_elem.get("ID", "")
            if not component_id:
                continue

            # Find associated DataLayer - can be in attribute or nested element
            data_layer_id = chart_elem.get("DataLayer", "")
            if not data_layer_id:
                # Look for nested DataLayer element
                dl = chart_elem.find(".//DataLayer")
                if dl is not None:
                    data_layer_id = dl.get("ID", "")

            # Extract chart properties
            properties = {
                "chart_type": chart_elem.get("ChartType", "Bar"),
                "stacking": chart_elem.get("Stacking", ""),
            }

            # Extract series information
            series_elems = chart_elem.findall(".//Series")
            if series_elems:
                properties["series_count"] = len(series_elems)
                # Extract column mappings from first series
                if series_elems:
                    first_series = series_elems[0]
                    properties["x_column"] = first_series.get("XDataColumn", "")
                    properties["y_column"] = first_series.get("YDataColumn", "")

            charts.append(VisualComponent(
                component_type="Chart",
                component_id=component_id,
                data_layer_id=data_layer_id,
                properties=properties
            ))

        return charts

    def _extract_datatables(self, root: etree.Element) -> List[VisualComponent]:
        """
        Extract DataTable components.

        Args:
            root: Root XML element

        Returns:
            List of VisualComponent objects for tables
        """
        tables = []

        for table_elem in root.xpath('.//DataTable'):
            component_id = table_elem.get("ID", "")
            if not component_id:
                continue

            # Find associated DataLayer - can be in attribute or nested element
            data_layer_id = table_elem.get("DataLayer", "")
            if not data_layer_id:
                # Look for nested DataLayer element
                dl = table_elem.find(".//DataLayer")
                if dl is not None:
                    data_layer_id = dl.get("ID", "")

            # Extract table properties
            properties = {}

            # Extract columns
            columns = []
            for col_elem in table_elem.findall(".//DataTableColumn"):
                col_header = col_elem.get("Header", "")
                col_data = col_elem.get("DataColumn", "")
                if col_header or col_data:
                    columns.append({
                        "header": col_header,
                        "data_column": col_data
                    })

            if columns:
                properties["columns"] = columns
                properties["column_count"] = len(columns)

            tables.append(VisualComponent(
                component_type="DataTable",
                component_id=component_id,
                data_layer_id=data_layer_id,
                properties=properties
            ))

        return tables

    def _extract_labels(self, root: etree.Element) -> List[VisualComponent]:
        """
        Extract Label components.

        Args:
            root: Root XML element

        Returns:
            List of VisualComponent objects for labels
        """
        labels = []

        for label_elem in root.xpath('.//Label'):
            component_id = label_elem.get("ID", "")
            caption = label_elem.get("Caption", "")

            # Only include labels with data bindings
            if "@Data." in caption:
                # Try to find associated DataLayer from parent context
                data_layer_id = ""
                parent = label_elem.getparent()
                while parent is not None and not data_layer_id:
                    data_layer_id = parent.get("DataLayer", "")
                    parent = parent.getparent()

                properties = {
                    "caption": caption,
                    "format": label_elem.get("Format", "")
                }

                labels.append(VisualComponent(
                    component_type="Label",
                    component_id=component_id or f"label_{len(labels)}",
                    data_layer_id=data_layer_id,
                    properties=properties
                ))

        return labels


def extract_report(lgx_file_path: str) -> ExtractedReport:
    """
    Convenience function to extract a report.

    Args:
        lgx_file_path: Path to the .lgx file

    Returns:
        ExtractedReport object
    """
    extractor = LogiExtractor()
    return extractor.extract_from_file(lgx_file_path)

# Logi to Power BI Paginated Reports (.rdl) Migration

## Technical Specification Document

**Version:** 1.0  
**Date:** January 2026  
**Purpose:** Automated conversion of 50+ Logi Analytics reports (.lgx) to Power BI Paginated Reports (.rdl)

---

## 1. Overview

### 1.1 Objective
Create an automated pipeline that:
1. Reads Logi reports (.lgx) from a source directory
2. Extracts all components (queries, parameters, data sources, visual elements)
3. Sends structured data to Claude API for translation
4. Validates the output .rdl file
5. Generates a migration report with status and issues

### 1.2 Core Principle
**Zero invention policy:** The LLM must ONLY translate existing components. It cannot add, remove, or modify any business logic, queries, parameters, or data sources.

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                        MIGRATION PIPELINE                        │
└──────────────────────────────────────────────────────────────────┘

┌─────────────┐    ┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│   PHASE 1   │───▶│   PHASE 2   │───▶│   PHASE 3   │───▶│   PHASE 4   │
│   Extract   │    │  Translate  │    │  Validate   │    │   Report    │
└─────────────┘    └─────────────┘    └─────────────┘    └─────────────┘
      │                  │                  │                  │
      ▼                  ▼                  ▼                  ▼
  Parse .lgx        Claude API        XML Schema         migration_
  Extract SQL       Conversion        SQL Integrity      report.json
  Extract Params    to .rdl           Param Check        
  Extract DS                          DS Validation      
```

---

## 3. Phase 1: Extraction

### 3.1 Components to Extract from .lgx

The extractor must parse and store these components in a structured format:

#### 3.1.1 Data Sources (ConnectionID)
```python
@dataclass
class DataSource:
    connection_id: str          # e.g., "connCoordinate"
    # Note: Connection strings are external, only IDs are in .lgx
```

#### 3.1.2 Parameters (DefaultRequestParams)
```python
@dataclass
class Parameter:
    name: str                   # e.g., "dateStartDate"
    default_value: str          # e.g., "@Date.LastQuarterStart~"
    data_type: str              # Inferred: Date, Text, Number
```

#### 3.1.3 SQL Queries (DataLayer Type="SQL")
```python
@dataclass
class Query:
    id: str                     # e.g., "dlBar"
    connection_id: str          # e.g., "connCoordinate"  
    sql_source: str             # Full SQL query text
    parameters_used: list[str]  # e.g., ["dateStartDate", "dateEndDate"]
```

#### 3.1.4 Visual Components
```python
@dataclass
class VisualComponent:
    component_type: str         # "Chart", "DataTable", "Label"
    component_id: str
    data_layer_id: str          # Reference to query
    properties: dict            # Type-specific properties
```

#### 3.1.5 Report Metadata
```python
@dataclass
class ReportMetadata:
    report_id: str
    caption: str
    description: str
```

### 3.2 Extraction Rules

| Logi Element | Extract As | Notes |
|--------------|------------|-------|
| `<DefaultRequestParams>` | Parameters | Each attribute = one parameter |
| `<DataLayer Type="SQL">` | Query | Preserve SQL exactly as-is |
| `@Request.paramName~` | Parameter reference | Map to RDL @paramName |
| `<ChartCanvas>` | Chart visual | Include Series, Axes config |
| `<DataTable>` | Tablix visual | Include columns, sorting |
| `ConnectionID="x"` | DataSource reference | Track all unique connections |

### 3.3 Extractor Output Schema

```json
{
  "source_file": "rpt_Advanced_Directives.lgx",
  "extraction_timestamp": "2026-01-07T10:30:00Z",
  "metadata": {
    "report_id": "rpt_Advanced_Directives",
    "caption": "Advanced Directives",
    "description": "Number of people enrolled..."
  },
  "data_sources": [
    {
      "connection_id": "connCoordinate"
    }
  ],
  "parameters": [
    {
      "name": "dateStartDate",
      "default_value": "@Date.LastQuarterStart~",
      "data_type": "DateTime"
    },
    {
      "name": "dateEndDate", 
      "default_value": "@Date.LastQuarterEnd~",
      "data_type": "DateTime"
    }
  ],
  "queries": [
    {
      "id": "dlBar",
      "connection_id": "connCoordinate",
      "sql_source": "SELECT ad.DisplayName AS Question...",
      "parameters_used": ["dateStartDate", "dateEndDate"]
    }
  ],
  "visuals": [
    {
      "component_type": "Chart",
      "component_id": "cnvAdvancedDirectives",
      "data_layer_id": "dlBar",
      "properties": {
        "chart_type": "Bar",
        "stacking": "StackedPercentage",
        "x_column": "Question",
        "y_column": "rdAggrAnswerCount"
      }
    }
  ]
}
```

---

## 4. Phase 2: Translation (Claude API)

### 4.1 Prompt Engineering Strategy

The prompt must be deterministic and constrained. Use a two-part approach:

#### Part A: System Prompt (Fixed)
```
You are an expert report translator. Your ONLY job is to convert Logi 
Analytics components to Power BI Paginated Report (.rdl) XML format.

STRICT RULES:
1. DO NOT modify any SQL queries - copy them exactly as provided
2. DO NOT add parameters that don't exist in the source
3. DO NOT change data types unless required by RDL syntax
4. DO NOT add visual elements not present in the source
5. DO NOT add sample/mock data
6. Use ONLY the connection IDs provided
7. Map @Request.paramName~ to @paramName (RDL syntax)
8. Return ONLY valid .rdl XML - no explanations, no markdown
```

#### Part B: User Prompt (Per Report)
```
Convert this extracted Logi report to .rdl format.

## EXTRACTION DATA (use exactly as provided):
{extraction_json}

## REQUIRED .rdl STRUCTURE:
1. XML declaration and Report namespace
2. DataSources section (one per unique connection_id)
3. DataSets section (one per query, SQL copied exactly)
4. ReportParameters section (one per parameter)
5. Body with visual elements mapped from source

## OUTPUT:
Return only the .rdl XML content.
```

### 4.2 API Call Configuration

```python
API_CONFIG = {
    "model": "claude-sonnet-4-20250514",
    "max_tokens": 16000,
    "temperature": 0,  # Deterministic output
}
```

### 4.3 Component Mapping Reference

Include this mapping in the prompt for consistency:

| Logi Component | RDL Equivalent |
|----------------|----------------|
| `<DataLayer Type="SQL">` | `<DataSet><Query><CommandText>` |
| `<DefaultRequestParams>` | `<ReportParameters><ReportParameter>` |
| `ConnectionID="x"` | `<DataSource><Name>x</Name>` |
| `<ChartCanvas>` | `<Chart>` |
| `<DataTable>` | `<Tablix>` |
| `<DataTableColumn>` | `<TablixColumn>` + `<TablixCell>` |
| `<Label Caption="@Data.x~">` | `<Textbox><Value>=Fields!x.Value</Value>` |
| `@Request.param~` | `@param` |
| `@Data.column~` | `=Fields!column.Value` |
| `Format="Short Date"` | `Format="d"` |

---

## 5. Phase 3: Validation

### 5.1 Validation Checks

Implement these validators to ensure output integrity:

#### 5.1.1 XML Schema Validation
```python
def validate_rdl_schema(rdl_content: str) -> ValidationResult:
    """
    Validate .rdl against Microsoft RDL 2016 schema.
    
    Checks:
    - Well-formed XML
    - Correct namespace declarations
    - Required elements present (Report, Body, DataSources, DataSets)
    """
```

#### 5.1.2 SQL Integrity Check
```python
def validate_sql_integrity(
    original_queries: list[Query],
    rdl_content: str
) -> ValidationResult:
    """
    Ensure ALL SQL queries are preserved exactly.
    
    Process:
    1. Extract <CommandText> from each DataSet in .rdl
    2. Normalize whitespace in both original and extracted
    3. Compare character-by-character
    4. Flag ANY differences as errors
    """
```

#### 5.1.3 Parameter Completeness
```python
def validate_parameters(
    original_params: list[Parameter],
    rdl_content: str
) -> ValidationResult:
    """
    Ensure all parameters exist in output.
    
    Checks:
    - Every original parameter has a <ReportParameter> in .rdl
    - Parameter names match exactly
    - Data types are compatible
    - No extra parameters were added
    """
```

#### 5.1.4 DataSource Validation
```python
def validate_datasources(
    original_ds: list[DataSource],
    rdl_content: str
) -> ValidationResult:
    """
    Ensure all data sources are declared.
    
    Checks:
    - Every ConnectionID has a corresponding <DataSource>
    - DataSet references valid DataSourceName
    """
```

#### 5.1.5 Visual Component Count
```python
def validate_visual_count(
    original_visuals: list[VisualComponent],
    rdl_content: str
) -> ValidationResult:
    """
    Ensure visual components are not added or removed.
    
    Checks:
    - Count of <Chart> matches original chart count
    - Count of <Tablix> matches original table count
    - No unexpected visual elements added
    """
```

### 5.2 Validation Result Schema

```python
@dataclass
class ValidationResult:
    check_name: str
    passed: bool
    errors: list[str]
    warnings: list[str]

@dataclass  
class ReportValidation:
    source_file: str
    output_file: str
    all_passed: bool
    checks: list[ValidationResult]
```

### 5.3 Validation Failure Handling

| Failure Type | Action |
|--------------|--------|
| XML Schema Error | Retry with Claude (max 2 retries) |
| SQL Mismatch | Flag as CRITICAL, do not save .rdl |
| Missing Parameter | Flag as CRITICAL, do not save .rdl |
| Missing DataSource | Flag as CRITICAL, do not save .rdl |
| Extra Visual | Flag as WARNING, save but mark for review |

---

## 6. Phase 4: Reporting

### 6.1 Migration Report Structure

```json
{
  "migration_run": {
    "timestamp": "2026-01-07T10:30:00Z",
    "total_files": 52,
    "successful": 48,
    "failed": 4,
    "warnings": 6
  },
  "results": [
    {
      "source": "rpt_Advanced_Directives.lgx",
      "output": "rpt_Advanced_Directives.rdl",
      "status": "SUCCESS",
      "validation": {
        "xml_schema": "PASS",
        "sql_integrity": "PASS",
        "parameters": "PASS",
        "datasources": "PASS",
        "visuals": "PASS"
      },
      "api_tokens_used": 4523,
      "processing_time_ms": 3200
    },
    {
      "source": "rpt_Problem_Report.lgx",
      "output": null,
      "status": "FAILED",
      "validation": {
        "xml_schema": "PASS",
        "sql_integrity": "FAIL",
        "parameters": "PASS",
        "datasources": "PASS",
        "visuals": "PASS"
      },
      "errors": [
        "SQL mismatch in dataset 'dlMain': Original has 'WHERE status = 1', output has 'WHERE status = '1''"
      ],
      "api_tokens_used": 5102,
      "processing_time_ms": 3800
    }
  ],
  "summary": {
    "total_queries_migrated": 87,
    "total_parameters_migrated": 124,
    "total_charts_migrated": 34,
    "total_tables_migrated": 52,
    "estimated_cost_usd": 1.23
  }
}
```

### 6.2 Console Output During Execution

```
[1/52] rpt_Advanced_Directives.lgx
       ├─ Extracting... ✓ (2 queries, 2 params, 2 visuals)
       ├─ Translating... ✓ (3.2s, 4523 tokens)
       ├─ Validating...
       │  ├─ XML Schema: ✓
       │  ├─ SQL Integrity: ✓
       │  ├─ Parameters: ✓
       │  ├─ DataSources: ✓
       │  └─ Visuals: ✓
       └─ Status: SUCCESS → rpt_Advanced_Directives.rdl

[2/52] rpt_Problem_Report.lgx
       ├─ Extracting... ✓ (1 query, 3 params, 1 visual)
       ├─ Translating... ✓ (3.8s, 5102 tokens)
       ├─ Validating...
       │  ├─ XML Schema: ✓
       │  ├─ SQL Integrity: ✗ CRITICAL
       │  │  └─ SQL mismatch in dataset 'dlMain'
       │  └─ [Skipping remaining checks]
       └─ Status: FAILED (not saved)
```

---

## 7. Project Structure

```
logi-to-rdl-migration/
├── src/
│   ├── __init__.py
│   ├── extractor.py        # Phase 1: Parse .lgx files
│   ├── translator.py       # Phase 2: Claude API integration
│   ├── validator.py        # Phase 3: Validation checks
│   ├── reporter.py         # Phase 4: Generate reports
│   ├── models.py           # Data classes
│   └── config.py           # Configuration constants
├── templates/
│   ├── system_prompt.txt   # Fixed system prompt
│   └── user_prompt.txt     # User prompt template
├── schemas/
│   └── rdl_2016.xsd        # RDL schema for validation
├── tests/
│   ├── test_extractor.py
│   ├── test_validator.py
│   └── fixtures/           # Sample .lgx files for testing
├── input/                  # Source .lgx files
├── output/                 # Generated .rdl files
├── reports/                # Migration reports
├── main.py                 # Entry point
├── requirements.txt
└── README.md
```

---

## 8. Configuration

### 8.1 Environment Variables

```bash
ANTHROPIC_API_KEY=sk-ant-...
LOG_LEVEL=INFO
MAX_RETRIES=2
RETRY_DELAY_SECONDS=5
```

### 8.2 Config File (config.yaml)

```yaml
input_directory: "./input"
output_directory: "./output"
reports_directory: "./reports"

api:
  model: "claude-sonnet-4-20250514"
  max_tokens: 16000
  temperature: 0
  rate_limit_delay_ms: 1000

validation:
  strict_sql_check: true
  fail_on_extra_visuals: false
  
logging:
  console: true
  file: "./logs/migration.log"
```

---

## 9. Error Handling

### 9.1 Retry Logic

```python
RETRY_CONFIG = {
    "max_retries": 2,
    "retry_on": [
        "XML_SCHEMA_ERROR",
        "API_TIMEOUT",
        "API_RATE_LIMIT"
    ],
    "no_retry_on": [
        "SQL_MISMATCH",
        "MISSING_PARAMETER",
        "MISSING_DATASOURCE"
    ]
}
```

### 9.2 Error Categories

| Category | Severity | Retry | Action |
|----------|----------|-------|--------|
| API Timeout | Medium | Yes | Wait and retry |
| Rate Limit | Low | Yes | Exponential backoff |
| XML Parse Error | Medium | Yes | Retry with simplified prompt |
| SQL Mismatch | Critical | No | Log and skip file |
| Missing Component | Critical | No | Log and skip file |
| Extra Component | Warning | No | Save with warning |

---

## 10. Testing Strategy

### 10.1 Unit Tests

- Extractor correctly parses all Logi elements
- Validator detects SQL mismatches
- Validator detects missing parameters
- Reporter generates correct JSON structure

### 10.2 Integration Tests

- End-to-end conversion of sample reports
- API retry logic works correctly
- Failed validations prevent file saving

### 10.3 Validation Test Cases

```python
# Test: SQL must be preserved exactly
ORIGINAL_SQL = "SELECT * FROM Users WHERE status = 1"
MODIFIED_SQL = "SELECT * FROM Users WHERE status = '1'"
assert validate_sql_integrity(ORIGINAL_SQL, MODIFIED_SQL).passed == False

# Test: All parameters must exist
ORIGINAL_PARAMS = ["startDate", "endDate", "userId"]
RDL_PARAMS = ["startDate", "endDate"]  # Missing userId
assert validate_parameters(ORIGINAL_PARAMS, RDL_PARAMS).passed == False
```

---

## 11. Execution

### 11.1 Command Line Interface

```bash
# Convert all files in input directory
python main.py

# Convert specific file
python main.py --file rpt_Advanced_Directives.lgx

# Dry run (extract and validate only, no API calls)
python main.py --dry-run

# Verbose output
python main.py --verbose

# Skip validation (not recommended)
python main.py --skip-validation
```

### 11.2 Expected Runtime

| Files | Estimated Time | Estimated Cost |
|-------|----------------|----------------|
| 10 | ~2-3 minutes | ~$0.25 |
| 50 | ~10-15 minutes | ~$1.25 |
| 100 | ~20-30 minutes | ~$2.50 |

---

## 12. Post-Migration Steps

### 12.1 Manual Review Required

After automated migration, manually verify:

1. **Connection Strings**: Add actual connection strings to DataSources
2. **Complex Charts**: Verify chart formatting matches original
3. **Conditional Formatting**: Review any color/style rules
4. **Shared Elements**: `<IncludeSharedElement>` references need manual handling

### 12.2 Deployment to Power BI Service

1. Open .rdl files in Visual Studio or Report Builder
2. Configure data source credentials
3. Test with sample data
4. Deploy to Power BI Report Server or Service

---

## 13. Limitations

| Limitation | Workaround |
|------------|------------|
| Shared elements (`<IncludeSharedElement>`) | Inline the shared content before migration |
| JavaScript/custom code in Logi | Manual conversion required |
| Complex drill-through actions | Manual configuration in .rdl |
| Logi-specific functions (`@Date.LastQuarterStart~`) | Map to RDL expressions manually |

---

## 14. Appendix

### 14.1 RDL Namespace Reference

```xml
<?xml version="1.0" encoding="utf-8"?>
<Report xmlns="http://schemas.microsoft.com/sqlserver/reporting/2016/01/reportdefinition" 
        xmlns:rd="http://schemas.microsoft.com/SQLServer/reporting/reportdesigner">
```

### 14.2 Sample Parameter Mapping

| Logi Default Value | RDL Expression |
|--------------------|----------------|
| `@Date.Today~` | `=Today()` |
| `@Date.LastQuarterStart~` | `=DateAdd(DateInterval.Quarter, -1, DateSerial(Year(Today()), (Int((Month(Today())-1)/3))*3+1, 1))` |
| `@Date.LastQuarterEnd~` | `=DateAdd(DateInterval.Day, -1, DateSerial(Year(Today()), (Int((Month(Today())-1)/3))*3+1, 1))` |
| `@Function.UserName~` | `=User!UserID` |

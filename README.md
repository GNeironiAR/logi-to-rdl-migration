# Logi to RDL Migration Tool

Automated pipeline for migrating Logi Analytics reports (.lgx) to Power BI Paginated Reports (.rdl) using Claude AI.

## Overview

This tool provides a complete automated migration solution that:
- Extracts all components from Logi reports (queries, parameters, data sources, visuals)
- Translates them to Power BI RDL format using Claude API
- Validates output to ensure integrity and completeness
- Generates comprehensive migration reports

**Key Feature: Zero Invention Policy** - The LLM only translates existing components without adding, removing, or modifying any business logic, queries, or parameters.

## Project Structure

```
logi-to-rdl-migration/
├── src/
│   ├── __init__.py
│   ├── extractor.py        # Phase 1: Parse .lgx files
│   ├── translator.py       # Phase 2: Claude API integration
│   ├── validator.py        # Phase 3: Validation checks
│   ├── reporter.py         # Phase 4: Generate reports
│   ├── models.py           # Data classes
│   └── config.py           # Configuration management
├── templates/
│   ├── system_prompt.txt   # System prompt for Claude
│   └── user_prompt.txt     # User prompt template
├── input/                  # Place your .lgx files here
├── output/                 # Generated .rdl files
├── reports/                # Migration reports (JSON)
├── logs/                   # Log files
├── main.py                 # Entry point
├── config.yaml             # Configuration file
├── requirements.txt        # Python dependencies
└── README.md              # This file
```

## Installation

### Prerequisites
- Python 3.9 or higher
- Anthropic API key (Claude)

### Setup Steps

1. **Clone or download the project**
   ```bash
   cd logi-to-rdl-migration
   ```

2. **Create a virtual environment**
   ```bash
   python -m venv venv
   ```

3. **Activate the virtual environment**
   - Windows:
     ```bash
     venv\Scripts\activate
     ```
   - Linux/Mac:
     ```bash
     source venv/bin/activate
     ```

4. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

5. **Configure API key**
   Create a `.env` file in the project root:
   ```bash
   ANTHROPIC_API_KEY=sk-ant-your-api-key-here
   MAX_RETRIES=2
   RETRY_DELAY_SECONDS=5
   LOG_LEVEL=INFO
   ```

6. **Verify configuration**
   Review `config.yaml` and adjust paths if needed:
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
   ```

## Usage

### Basic Usage

1. **Place your .lgx files in the input directory**
   ```bash
   cp /path/to/reports/*.lgx ./input/
   ```

2. **Run the migration**
   ```bash
   python main.py
   ```

### Command Line Options

```bash
# Process all .lgx files in input directory
python main.py

# Process a specific file
python main.py --file rpt_Advanced_Directives.lgx

# Dry run (extract only, no API calls)
python main.py --dry-run

# Skip validation (not recommended)
python main.py --skip-validation

# Verbose output (DEBUG level logging)
python main.py --verbose

# Combine options
python main.py --file report.lgx --verbose
```

### Example Output

```
======================================================================
Logi to RDL Migration Tool
======================================================================
Input directory:  ./input
Output directory: ./output
API Model:        claude-sonnet-4-20250514
Found 2 file(s) to process
======================================================================

[1/2] rpt_Advanced_Directives.lgx
       ├─ Extracting...
       ├─ ✓ (2 queries, 2 params, 2 visuals)
       ├─ Translating...
       ├─ ✓ (4523 tokens, 3.2s)
       ├─ Validating...
       │  ├─ xml_schema: ✓
       │  ├─ sql_integrity: ✓
       │  ├─ parameters: ✓
       │  ├─ datasources: ✓
       │  ├─ visuals: ✓
       └─ ✓ Status: SUCCESS → rpt_Advanced_Directives.rdl

[2/2] rpt_Problem_Report.lgx
       ├─ Extracting...
       ├─ ✓ (1 query, 3 params, 1 visual)
       ├─ Translating...
       ├─ ✓ (5102 tokens, 3.8s)
       ├─ Validating...
       │  ├─ xml_schema: ✓
       │  ├─ sql_integrity: ✗
       │  │  └─ SQL mismatch in dataset 'dlMain'
       └─ ✗ Status: FAILED (not saved)

======================================================================
MIGRATION SUMMARY
======================================================================
Total files processed: 2
Successful:            1
Failed:                1
Warnings:              0

Total tokens used:     9,625
Estimated cost:        $0.09
Total time:            7.0s

Failed files:
  - rpt_Problem_Report.lgx
    • SQL mismatch in dataset 'dlMain': Original and RDL SQL do not match exactly
======================================================================
```

## Migration Process

The tool implements a 4-phase migration pipeline:

### Phase 1: Extraction
- Parses .lgx XML files
- Extracts data sources (connection IDs)
- Extracts parameters from DefaultRequestParams
- Extracts SQL queries from DataLayer elements
- Extracts visual components (Charts, DataTables, Labels)
- Extracts report metadata

### Phase 2: Translation
- Sends extracted components to Claude API
- Uses deterministic prompts (temperature=0)
- Enforces zero invention policy
- Receives RDL XML output
- Includes retry logic for transient errors

### Phase 3: Validation
Performs 5 validation checks:

1. **XML Schema** - Validates well-formed XML and correct namespaces
2. **SQL Integrity** - Ensures SQL queries match exactly (critical)
3. **Parameters** - Verifies all parameters are present
4. **Data Sources** - Confirms all connection IDs exist
5. **Visual Components** - Checks visual element counts

Critical errors (SQL mismatches, missing parameters/datasources) prevent file saving.

### Phase 4: Reporting
- Generates JSON migration report
- Includes per-file results and validation status
- Provides token usage and cost estimates
- Tracks processing times
- Saves to `reports/migration_report_TIMESTAMP.json`

## Configuration

### Environment Variables (.env)

| Variable | Required | Description | Default |
|----------|----------|-------------|---------|
| `ANTHROPIC_API_KEY` | Yes | Your Claude API key | - |
| `MAX_RETRIES` | No | API retry attempts | 2 |
| `RETRY_DELAY_SECONDS` | No | Delay between retries | 5 |
| `LOG_LEVEL` | No | Logging level | INFO |

### Config File (config.yaml)

| Setting | Description |
|---------|-------------|
| `input_directory` | Location of .lgx source files |
| `output_directory` | Where to save .rdl files |
| `reports_directory` | Where to save migration reports |
| `api.model` | Claude model to use |
| `api.max_tokens` | Maximum tokens per request |
| `api.temperature` | Temperature (0 for deterministic) |
| `validation.strict_sql_check` | Enforce exact SQL matching |
| `validation.fail_on_extra_visuals` | Treat extra visuals as errors |

## Validation Rules

### Critical Errors (File Not Saved)
- SQL queries do not match exactly
- Missing parameters
- Missing data sources
- Invalid XML schema

### Warnings (File Saved)
- Extra visual components (if `fail_on_extra_visuals: false`)
- Type mismatches in parameters
- Missing XML declaration

## Troubleshooting

### Common Issues

**Error: "ANTHROPIC_API_KEY environment variable is required"**
- Solution: Create a `.env` file with your API key

**Error: "No .lgx files found in ./input"**
- Solution: Place your .lgx files in the input directory

**Error: "Configuration file not found: config.yaml"**
- Solution: Ensure config.yaml exists in the project root

**Validation Error: "SQL mismatch in dataset"**
- Cause: Claude modified the SQL query
- Solution: Review the query in the log, retry, or manually fix the output
- Note: Files with SQL mismatches are NOT saved to prevent data corruption

**API Timeout or Rate Limit**
- The tool automatically retries with exponential backoff
- Adjust `MAX_RETRIES` and `RETRY_DELAY_SECONDS` in .env if needed

### Logging

Logs are written to two locations:
1. **Console** - Real-time progress and summary
2. **File** - Detailed logs at `logs/migration.log`

Enable verbose logging for debugging:
```bash
python main.py --verbose
```

## Important Notes

### Zero Invention Policy
The migration tool enforces a **zero invention policy**:
- The LLM ONLY translates existing components
- NO business logic, queries, or parameters are added
- NO modifications to SQL queries
- NO additional data sources or visuals
- Validation ensures strict compliance

### Manual Review Required
After automated migration, manually verify:
1. **Connection Strings** - Add actual connection strings to DataSources in .rdl files
2. **Complex Charts** - Verify chart formatting matches the original
3. **Conditional Formatting** - Review color and style rules
4. **Shared Elements** - `<IncludeSharedElement>` references need manual handling

### Known Limitations
- **Shared Elements** - Not supported, must be inlined before migration
- **JavaScript/Custom Code** - Requires manual conversion
- **Complex Drill-through** - Manual configuration needed in .rdl
- **Logi-specific Functions** - Some expressions (e.g., `@Date.LastQuarterStart~`) need manual mapping

## Cost Estimates

Based on Claude Sonnet 4 pricing (approximate):

| Reports | Est. Time | Est. Cost |
|---------|-----------|-----------|
| 10 | 2-3 min | $0.25 |
| 50 | 10-15 min | $1.25 |
| 100 | 20-30 min | $2.50 |

Actual costs depend on report complexity and token usage.

## Post-Migration Steps

1. **Review Migration Report**
   - Check `reports/migration_report_TIMESTAMP.json`
   - Review any failed or warning files

2. **Configure Data Sources**
   - Open .rdl files in Visual Studio or Report Builder
   - Add connection strings to DataSource elements
   - Configure credentials

3. **Test Reports**
   - Test with sample data
   - Verify queries execute correctly
   - Confirm visuals render as expected

4. **Deploy to Power BI**
   - Deploy to Power BI Report Server or Service
   - Configure data source connections
   - Set up report parameters

## Support and Contribution

For issues, questions, or contributions, please contact your team lead or refer to the project documentation in `docs/logi-to-rdl-migration-doc.md`.

## Version History

- **1.0** (January 2026) - Initial release
  - 4-phase migration pipeline
  - Claude API integration
  - Comprehensive validation
  - JSON reporting

## License

Internal tool for CaseWorthy use only.

"""
Module to call Claude API for translation from Logi to RDL format.

This module implements Phase 2 of the migration pipeline: sending extracted
components to Claude API and receiving translated .rdl XML content.
"""
import json
import time
import logging
from pathlib import Path
from typing import Optional, Tuple
from anthropic import Anthropic, APIError, APITimeoutError, RateLimitError

from .models import ExtractedReport
from .config import Config


logger = logging.getLogger(__name__)


class TranslationError(Exception):
    """Exception raised when translation fails."""
    pass


class LogiToRDLTranslator:
    """
    Translates extracted Logi components to RDL format using Claude API.

    The translator uses a deterministic prompt strategy with zero temperature
    to ensure consistent output and adherence to the zero invention policy.
    """

    def __init__(self, config: Config):
        """
        Initialize the translator with configuration.

        Args:
            config: Configuration object containing API settings
        """
        self.config = config
        self.client = Anthropic(api_key=config.anthropic_api_key)
        self.system_prompt = self._load_system_prompt()
        self.user_prompt_template = self._load_user_prompt_template()

    def _load_system_prompt(self) -> str:
        """
        Load the fixed system prompt.

        Returns:
            System prompt string
        """
        # Try to load from template file first
        template_path = Path("templates/system_prompt.txt")
        if template_path.exists():
            with open(template_path, "r", encoding="utf-8") as f:
                return f.read()

        # Fallback to embedded prompt
        return """You are an expert report translator. Your ONLY job is to convert Logi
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

Component Mapping Reference:
- <DataLayer Type="SQL"> → <DataSet><Query><CommandText>
- <DefaultRequestParams> → <ReportParameters><ReportParameter>
- ConnectionID="x" → <DataSource><Name>x</Name>
- <ChartCanvas> → <Chart>
- <DataTable> → <Tablix>
- <DataTableColumn> → <TablixColumn> + <TablixCell>
- <Label Caption="@Data.x~"> → <Textbox><Value>=Fields!x.Value</Value>
- @Request.param~ → @param
- @Data.column~ → =Fields!column.Value
- Format="Short Date" → Format="d"

RDL STRUCTURE REQUIREMENTS:
1. XML declaration: <?xml version="1.0" encoding="utf-8"?>
2. Report namespace: xmlns="http://schemas.microsoft.com/sqlserver/reporting/2016/01/reportdefinition"
3. DataSources section (one per unique connection_id)
4. DataSets section (one per query, SQL copied exactly)
5. ReportParameters section (one per parameter)
6. Body with visual elements mapped from source"""

    def _load_user_prompt_template(self) -> str:
        """
        Load the user prompt template.

        Returns:
            User prompt template string
        """
        # Try to load from template file first
        template_path = Path("templates/user_prompt.txt")
        if template_path.exists():
            with open(template_path, "r", encoding="utf-8") as f:
                return f.read()

        # Fallback to embedded template
        return """Convert this extracted Logi report to .rdl format.

## EXTRACTION DATA (use exactly as provided):
{extraction_json}

## REQUIRED .rdl STRUCTURE:
1. XML declaration and Report namespace
2. DataSources section (one per unique connection_id)
3. DataSets section (one per query, SQL copied exactly)
4. ReportParameters section (one per parameter)
5. Body with visual elements mapped from source

## OUTPUT:
Return only the .rdl XML content."""

    def translate(self, extracted_report: ExtractedReport) -> Tuple[str, int]:
        """
        Translate extracted Logi report to RDL format.

        Args:
            extracted_report: Extracted report data

        Returns:
            Tuple of (RDL XML content, tokens used)

        Raises:
            TranslationError: If translation fails after retries
        """
        logger.info(f"Translating {extracted_report.source_file}")

        # Convert extracted report to JSON
        extraction_json = json.dumps(
            extracted_report.to_dict(),
            indent=2,
            ensure_ascii=False
        )

        # Build user prompt
        user_prompt = self.user_prompt_template.format(
            extraction_json=extraction_json
        )

        # Call API with retry logic
        rdl_content, tokens_used = self._call_api_with_retry(
            user_prompt=user_prompt,
            max_retries=self.config.max_retries
        )

        logger.info(
            f"Translation complete: {tokens_used} tokens used"
        )

        return rdl_content, tokens_used

    def _call_api_with_retry(
        self,
        user_prompt: str,
        max_retries: int
    ) -> Tuple[str, int]:
        """
        Call Claude API with retry logic for transient errors.

        Args:
            user_prompt: User prompt content
            max_retries: Maximum number of retry attempts

        Returns:
            Tuple of (response content, tokens used)

        Raises:
            TranslationError: If all retries are exhausted
        """
        last_error = None

        for attempt in range(max_retries + 1):
            try:
                if attempt > 0:
                    # Wait before retry
                    delay = self.config.retry_delay_seconds * (2 ** (attempt - 1))
                    logger.info(f"Retrying in {delay} seconds... (attempt {attempt + 1}/{max_retries + 1})")
                    time.sleep(delay)

                # Call API with streaming for long requests
                content_parts = []
                input_tokens = 0
                output_tokens = 0

                with self.client.messages.stream(
                    model=self.config.api.model,
                    max_tokens=self.config.api.max_tokens,
                    temperature=self.config.api.temperature,
                    system=self.system_prompt,
                    messages=[
                        {
                            "role": "user",
                            "content": user_prompt
                        }
                    ]
                ) as stream:
                    for text in stream.text_stream:
                        content_parts.append(text)

                    # Get final message for token usage
                    final_message = stream.get_final_message()
                    input_tokens = final_message.usage.input_tokens
                    output_tokens = final_message.usage.output_tokens

                content = "".join(content_parts)

                # Check for empty response
                if not content.strip():
                    raise TranslationError("Empty response from API")

                # Remove markdown code blocks if present
                content = self._clean_response(content)

                # Get token usage
                tokens_used = input_tokens + output_tokens

                return content, tokens_used

            except RateLimitError as e:
                logger.warning(f"Rate limit hit: {e}")
                last_error = e
                # Rate limits should be retried
                continue

            except APITimeoutError as e:
                logger.warning(f"API timeout: {e}")
                last_error = e
                # Timeouts should be retried
                continue

            except APIError as e:
                logger.error(f"API error: {e}")
                # Some API errors should not be retried
                if "invalid" in str(e).lower():
                    raise TranslationError(f"API error: {e}")
                last_error = e
                continue

            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                raise TranslationError(f"Unexpected error: {e}")

        # All retries exhausted
        raise TranslationError(
            f"Translation failed after {max_retries + 1} attempts. "
            f"Last error: {last_error}"
        )

    def _clean_response(self, content: str) -> str:
        """
        Clean API response by removing markdown code blocks and fixing common XML issues.

        Args:
            content: Raw API response

        Returns:
            Cleaned XML content
        """
        import re

        # Remove markdown code blocks (```xml ... ``` or ``` ... ```)
        if "```" in content:
            lines = content.split("\n")
            cleaned_lines = []
            in_code_block = False

            for line in lines:
                if line.strip().startswith("```"):
                    in_code_block = not in_code_block
                    continue
                if not in_code_block or line.strip().startswith("<?xml"):
                    cleaned_lines.append(line)
                elif in_code_block:
                    cleaned_lines.append(line)

            content = "\n".join(cleaned_lines)

        content = content.strip()

        # Ensure content starts with XML declaration
        if not content.startswith("<?xml"):
            # Try to find XML declaration in content
            xml_start = content.find("<?xml")
            if xml_start > 0:
                content = content[xml_start:]
            elif not content.startswith("<"):
                # Add XML declaration if missing
                content = '<?xml version="1.0" encoding="utf-8"?>\n' + content

        # Remove any text after closing </Report> tag
        report_end = content.rfind("</Report>")
        if report_end > 0:
            content = content[:report_end + len("</Report>")]

        # Fix common XML issues
        # 1. Remove invalid control characters (except tab, newline, carriage return)
        content = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', content)

        # 2. Fix unescaped ampersands in SQL (common issue)
        # Only escape & that are not already part of entities
        content = re.sub(r'&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)', '&amp;', content)

        # 3. Fix unescaped < in SQL CDATA or text content (but not in tags)
        # This is tricky - we need to be careful not to break valid XML

        # 4. Ensure Report tag is properly closed
        if "</Report>" not in content and "<Report" in content:
            # Report tag was truncated - try to close it
            content += "\n</Report>"
            logger.warning("Added missing </Report> closing tag")

        return content

    def translate_with_validation_retry(
        self,
        extracted_report: ExtractedReport,
        validation_callback=None
    ) -> Tuple[str, int, int]:
        """
        Translate with automatic retry on validation failures.

        This method attempts translation and allows for retry if validation
        fails with XML schema errors.

        Args:
            extracted_report: Extracted report data
            validation_callback: Optional callback function that validates
                                 the RDL content and returns True if valid

        Returns:
            Tuple of (RDL XML content, tokens used, retry count)

        Raises:
            TranslationError: If translation fails after all retries
        """
        max_validation_retries = 2
        total_tokens = 0
        retry_count = 0

        for attempt in range(max_validation_retries + 1):
            try:
                # Perform translation
                rdl_content, tokens = self.translate(extracted_report)
                total_tokens += tokens

                # If validation callback provided, validate
                if validation_callback:
                    if validation_callback(rdl_content):
                        return rdl_content, total_tokens, retry_count
                    else:
                        # Validation failed
                        if attempt < max_validation_retries:
                            logger.warning(
                                f"Validation failed, retrying translation "
                                f"(attempt {attempt + 1}/{max_validation_retries})"
                            )
                            retry_count += 1
                            time.sleep(self.config.retry_delay_seconds)
                            continue
                        else:
                            raise TranslationError(
                                "Validation failed after all retry attempts"
                            )
                else:
                    # No validation, return immediately
                    return rdl_content, total_tokens, retry_count

            except TranslationError:
                raise

        raise TranslationError("Translation failed after validation retries")


def translate_report(
    extracted_report: ExtractedReport,
    config: Config
) -> Tuple[str, int]:
    """
    Convenience function to translate a report.

    Args:
        extracted_report: Extracted report data
        config: Configuration object

    Returns:
        Tuple of (RDL XML content, tokens used)
    """
    translator = LogiToRDLTranslator(config)
    return translator.translate(extracted_report)

"""
Configuration management for Logi to RDL migration.
"""
import os
import yaml
from pathlib import Path
from typing import Dict, Any
from dataclasses import dataclass


@dataclass
class APIConfig:
    """API configuration settings."""
    model: str
    max_tokens: int
    temperature: float
    rate_limit_delay_ms: int


@dataclass
class ValidationConfig:
    """Validation configuration settings."""
    strict_sql_check: bool
    fail_on_extra_visuals: bool


@dataclass
class LoggingConfig:
    """Logging configuration settings."""
    console: bool
    file: str
    level: str


@dataclass
class Config:
    """Main configuration object."""
    input_directory: str
    output_directory: str
    reports_directory: str
    api: APIConfig
    validation: ValidationConfig
    logging: LoggingConfig
    
    # Environment variables
    anthropic_api_key: str
    max_retries: int
    retry_delay_seconds: int


class ConfigLoader:
    """Loads configuration from YAML and environment variables."""
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = Path(config_path)
        self._load_env_variables()
    
    def _load_env_variables(self):
        """Load environment variables from .env file if it exists."""
        env_file = Path(".env")
        if env_file.exists():
            with open(env_file) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        os.environ[key.strip()] = value.strip()
    
    def load(self) -> Config:
        """Load configuration from YAML and environment."""
        # Load YAML config
        if not self.config_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {self.config_path}")
        
        with open(self.config_path) as f:
            config_data = yaml.safe_load(f)
        
        # Get environment variables
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable is required")
        
        max_retries = int(os.getenv("MAX_RETRIES", "2"))
        retry_delay = int(os.getenv("RETRY_DELAY_SECONDS", "5"))
        
        # Override log level from environment if present
        log_level = os.getenv("LOG_LEVEL", config_data["logging"]["level"])
        config_data["logging"]["level"] = log_level
        
        # Build config object
        return Config(
            input_directory=config_data["input_directory"],
            output_directory=config_data["output_directory"],
            reports_directory=config_data["reports_directory"],
            api=APIConfig(
                model=config_data["api"]["model"],
                max_tokens=config_data["api"]["max_tokens"],
                temperature=config_data["api"]["temperature"],
                rate_limit_delay_ms=config_data["api"]["rate_limit_delay_ms"]
            ),
            validation=ValidationConfig(
                strict_sql_check=config_data["validation"]["strict_sql_check"],
                fail_on_extra_visuals=config_data["validation"]["fail_on_extra_visuals"]
            ),
            logging=LoggingConfig(
                console=config_data["logging"]["console"],
                file=config_data["logging"]["file"],
                level=log_level
            ),
            anthropic_api_key=api_key,
            max_retries=max_retries,
            retry_delay_seconds=retry_delay
        )


# Global config instance
_config: Config = None


def get_config() -> Config:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        loader = ConfigLoader()
        _config = loader.load()
    return _config


def reload_config(config_path: str = "config.yaml"):
    """Reload configuration from file."""
    global _config
    loader = ConfigLoader(config_path)
    _config = loader.load()
    return _config

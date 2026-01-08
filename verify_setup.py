#!/usr/bin/env python3
"""
Quick verification script to check project setup.
"""
import sys
from pathlib import Path

def check_file_exists(filepath, description):
    """Check if a file exists."""
    path = Path(filepath)
    if path.exists():
        print(f"✓ {description}: {filepath}")
        return True
    else:
        print(f"✗ {description}: {filepath} (NOT FOUND)")
        return False

def verify_project():
    """Verify project structure and files."""
    print("=" * 60)
    print("Logi to RDL Migration - Project Verification")
    print("=" * 60)
    print()
    
    all_ok = True
    
    # Core modules
    print("Core Python Modules:")
    all_ok &= check_file_exists("src/__init__.py", "Package init")
    all_ok &= check_file_exists("src/models.py", "Data models")
    all_ok &= check_file_exists("src/config.py", "Configuration")
    all_ok &= check_file_exists("src/extractor.py", "Extractor (Phase 1)")
    all_ok &= check_file_exists("src/translator.py", "Translator (Phase 2)")
    all_ok &= check_file_exists("src/validator.py", "Validator (Phase 3)")
    all_ok &= check_file_exists("src/reporter.py", "Reporter (Phase 4)")
    print()
    
    # Entry point
    print("Entry Point:")
    all_ok &= check_file_exists("main.py", "Main script")
    print()
    
    # Configuration files
    print("Configuration Files:")
    all_ok &= check_file_exists("config.yaml", "Configuration")
    all_ok &= check_file_exists("requirements.txt", "Dependencies")
    all_ok &= check_file_exists(".env.example", "Environment template")
    print()
    
    # Templates
    print("Prompt Templates:")
    all_ok &= check_file_exists("templates/system_prompt.txt", "System prompt")
    all_ok &= check_file_exists("templates/user_prompt.txt", "User prompt")
    print()
    
    # Documentation
    print("Documentation:")
    all_ok &= check_file_exists("README.md", "README")
    all_ok &= check_file_exists("docs/logi-to-rdl-migration-doc.md", "Specification")
    print()
    
    # Directories
    print("Required Directories:")
    for dir_name in ["input", "output", "reports", "logs", "schemas", "tests"]:
        path = Path(dir_name)
        if path.exists() and path.is_dir():
            print(f"✓ {dir_name}/")
        else:
            print(f"✗ {dir_name}/ (NOT FOUND)")
            all_ok = False
    print()
    
    # Check for .env file
    print("Environment Setup:")
    if Path(".env").exists():
        print("✓ .env file exists")
    else:
        print("⚠ .env file not found (copy from .env.example and add your API key)")
        print("  Run: copy .env.example .env")
    print()
    
    print("=" * 60)
    if all_ok:
        print("✓ Project structure is complete!")
        print("\nNext steps:")
        print("1. Create .env file with your ANTHROPIC_API_KEY")
        print("2. Install dependencies: pip install -r requirements.txt")
        print("3. Place .lgx files in the input/ directory")
        print("4. Run: python main.py")
    else:
        print("✗ Some files or directories are missing!")
        return 1
    
    return 0

if __name__ == "__main__":
    sys.exit(verify_project())

#!/usr/bin/env python3
"""
Main script to merge Airtable data with filelists and generate unified YAML database.
"""

import sys
from pathlib import Path

# Add scripts directory to path
scripts_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(scripts_dir))

# Import transformation modules
from transform_airtable import main as transform_main
try:
    from match_files import main as match_main
    HAS_MATCH = True
except ImportError:
    HAS_MATCH = False
    print("Warning: match_files module not available")
from generate_yaml import main as generate_main


def main():
    """Main merging pipeline."""
    print("=" * 60)
    print("Ruarxive Database Merge Pipeline")
    print("=" * 60)
    
    # Step 1: Transform Airtable data
    print("\n[Step 1/3] Transforming Airtable data...")
    try:
        transform_main()
    except Exception as e:
        print(f"ERROR: Failed to transform Airtable data: {e}")
        sys.exit(1)
    
    # Step 2: Match files to records
    print("\n[Step 2/3] Matching files to records...")
    if HAS_MATCH:
        try:
            match_main()
        except Exception as e:
            print(f"WARNING: Failed to match files: {e}")
            print("Continuing without file matching...")
    else:
        print("Skipping file matching (module not available)")
    
    # Step 3: Generate YAML files
    print("\n[Step 3/3] Generating YAML database...")
    try:
        generate_main()
    except Exception as e:
        print(f"ERROR: Failed to generate YAML files: {e}")
        sys.exit(1)
    
    print("\n" + "=" * 60)
    print("✓ Merge pipeline complete!")
    print("=" * 60)


if __name__ == '__main__':
    main()

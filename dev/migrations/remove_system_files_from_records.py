#!/usr/bin/env python3
"""
Remove system/internal files from resources in all record files.
These are files created by web scraping tools (wpull, httrack) that shouldn't be in public records.
"""

import yaml
import logging
import sys
from pathlib import Path
from typing import Dict, List

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Files to remove from resources
FILES_TO_REMOVE = {
    'wpull.log',
    'concurrency',
    'lock.mdb',
    'skipped_max_content_lengthvideo',  # As specified by user
    'skipped_max_content_length',  # Also handle this variant
    'max_content_length',
    'igoff',
    'delay',
    'igsets',
    'cookies.txt',
    'skipped_videos',
    'ignores',
    'all_start_urls',
    'start_url',
    'id',
    'custom_hooks.py',
    'video',
    'nohup.out',
}


def load_yaml_file(file_path: Path) -> Dict:
    """Load YAML file safely."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.warning(f"Error loading {file_path}: {e}")
        return {}


def save_yaml_file(file_path: Path, data: Dict) -> bool:
    """Save YAML file safely."""
    try:
        with open(file_path, 'w', encoding='utf-8') as f:
            yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        return True
    except Exception as e:
        logger.error(f"Error saving {file_path}: {e}")
        return False


def should_remove_file(filename: str) -> bool:
    """Check if a file should be removed based on name."""
    if not filename:
        return False
    
    # Check exact matches
    if filename in FILES_TO_REMOVE:
        return True
    
    # Check for files ending with cookie.txt
    if filename.endswith('cookie.txt'):
        return True
    
    return False


def remove_system_files(record_data: Dict) -> bool:
    """Remove system files from resources list. Returns True if changes were made."""
    if 'resources' not in record_data:
        return False
    
    if not isinstance(record_data['resources'], list):
        return False
    
    original_count = len(record_data['resources'])
    
    # Filter out system files
    record_data['resources'] = [
        resource for resource in record_data['resources']
        if isinstance(resource, dict) and not should_remove_file(resource.get('name'))
    ]
    
    new_count = len(record_data['resources'])
    
    return new_count < original_count


def main():
    """Main function to remove system files from all records."""
    project_root = Path(__file__).resolve().parent.parent.parent
    records_dir = project_root / 'data' / 'records'
    
    if not records_dir.exists():
        logger.error(f"Records directory not found: {records_dir}")
        sys.exit(1)
    
    logger.info("Scanning record files...")
    updated_count = 0
    total_files_removed = 0
    error_count = 0
    
    # Process all record files
    for record_file in records_dir.rglob('*.yaml'):
        # Skip file list files if any
        if record_file.name.endswith('_files.yaml'):
            continue
        
        try:
            record_data = load_yaml_file(record_file)
            if not record_data:
                continue
            
            # Count files before removal
            files_before = len(record_data.get('resources', []))
            
            # Remove system files
            if remove_system_files(record_data):
                files_removed = files_before - len(record_data.get('resources', []))
                if save_yaml_file(record_file, record_data):
                    updated_count += 1
                    total_files_removed += files_removed
                    logger.debug(f"Removed {files_removed} system file(s) from {record_file.name}")
        except Exception as e:
            logger.error(f"Error processing {record_file}: {e}")
            error_count += 1
    
    logger.info(f"\n✓ Complete!")
    logger.info(f"  Updated: {updated_count} records")
    logger.info(f"  Total system files removed: {total_files_removed}")
    logger.info(f"  Errors: {error_count} records")


if __name__ == '__main__':
    main()

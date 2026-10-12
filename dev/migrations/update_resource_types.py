#!/usr/bin/env python3
"""
Update resource types in records based on URL postfixes.
"""

import yaml
import logging
import sys
from pathlib import Path
from typing import Dict, Optional

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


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


def get_resource_type(url: str) -> Optional[str]:
    """
    Determine resource type based on URL postfix.
    Returns None if no match found.
    """
    if not url:
        return None
    
    url_lower = url.lower()
    
    # Check in order of specificity (longer postfixes first)
    # 1. wpull.db
    if url_lower.endswith('wpull.db'):
        return 'wpull database'
    
    # 2. log.xz or log.gz
    if url_lower.endswith('.log.xz') or url_lower.endswith('.log.gz'):
        return 'wpull log'
    
    # 3. warc, warc.gz, or warc.xz
    if url_lower.endswith('.warc.xz') or url_lower.endswith('.warc.gz') or url_lower.endswith('.warc'):
        return 'WARC'
    
    # 4. cdx, cdx.gz, or cdx.xz
    if url_lower.endswith('.cdx.xz') or url_lower.endswith('.cdx.gz') or url_lower.endswith('.cdx'):
        return 'CDX'
    
    return None


def update_resource_types(record_data: Dict) -> bool:
    """Update resource types based on URL postfixes. Returns True if changes were made."""
    if 'resources' not in record_data:
        return False
    
    if not isinstance(record_data['resources'], list):
        return False
    
    changed = False
    
    for resource in record_data['resources']:
        if not isinstance(resource, dict):
            continue
        
        url = resource.get('url', '')
        new_type = get_resource_type(url)
        
        if new_type:
            current_type = resource.get('type', '')
            if current_type != new_type:
                resource['type'] = new_type
                changed = True
    
    return changed


def main():
    """Main function to update resource types in all records."""
    project_root = Path(__file__).resolve().parent.parent.parent
    records_dir = project_root / 'data' / 'records'
    
    if not records_dir.exists():
        logger.error(f"Records directory not found: {records_dir}")
        sys.exit(1)
    
    logger.info("Scanning record files...")
    updated_count = 0
    total_resources_updated = 0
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
            
            # Count resources before update
            resources_before = len(record_data.get('resources', []))
            
            # Update resource types
            if update_resource_types(record_data):
                # Count how many resources were updated
                resources_updated = sum(
                    1 for r in record_data.get('resources', [])
                    if isinstance(r, dict) and r.get('type') and r.get('type') != ''
                )
                if save_yaml_file(record_file, record_data):
                    updated_count += 1
                    total_resources_updated += resources_updated
                    logger.debug(f"Updated resource types in {record_file.name}")
        except Exception as e:
            logger.error(f"Error processing {record_file}: {e}")
            error_count += 1
    
    logger.info(f"\n✓ Complete!")
    logger.info(f"  Updated: {updated_count} records")
    logger.info(f"  Total resources with types updated: {total_resources_updated}")
    logger.info(f"  Errors: {error_count} records")


if __name__ == '__main__':
    main()

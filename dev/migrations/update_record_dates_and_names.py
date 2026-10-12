#!/usr/bin/env python3
"""
Update records with collection dates and regenerate names.
Extracts dates from resources and filenames, adds/updates "created" field,
and regenerates record names for records where name == id.
"""

import yaml
import logging
import sys
import re
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime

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


def extract_date_from_filename(filename: str) -> Optional[str]:
    """
    Extract YYYY-MM-DD pattern from filename.
    Pattern: -YYYY-MM-DD- (e.g., -2017-05-14-)
    Returns date string in YYYY-MM-DD format or None.
    """
    if not filename:
        return None
    
    # Pattern: -YYYY-MM-DD- or -YYYY-MM-DD (at end)
    pattern = r'-(\d{4}-\d{2}-\d{2})(?:-|$)'
    match = re.search(pattern, filename)
    
    if match:
        date_str = match.group(1)
        # Validate date format
        try:
            datetime.strptime(date_str, '%Y-%m-%d')
            return date_str
        except ValueError:
            return None
    
    return None


def parse_date(date_str: str) -> Optional[datetime]:
    """Parse date string in various formats to datetime object."""
    if not date_str:
        return None
    
    # Try ISO format with time: YYYY-MM-DDTHH:MM:SS
    formats = [
        '%Y-%m-%dT%H:%M:%S',
        '%Y-%m-%dT%H:%M:%S.%f',
        '%Y-%m-%d',
    ]
    
    for fmt in formats:
        try:
            # Try to parse the full string
            return datetime.strptime(date_str, fmt)
        except ValueError:
            # Try with substring if format doesn't match exactly
            try:
                if fmt == '%Y-%m-%dT%H:%M:%S' and len(date_str) >= 19:
                    return datetime.strptime(date_str[:19], fmt)
                elif fmt == '%Y-%m-%d' and len(date_str) >= 10:
                    return datetime.strptime(date_str[:10], fmt)
            except ValueError:
                continue
    
    return None


def extract_date_from_resources(resources: List[Dict]) -> Optional[str]:
    """
    Extract dates from resources.
    Priority: WARC files modification dates, then other resources.
    Returns earliest date found as ISO datetime string.
    """
    if not resources or not isinstance(resources, list):
        return None
    
    warc_dates = []
    other_dates = []
    
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        
        modified = resource.get('modified')
        if not modified:
            continue
        
        resource_type = resource.get('type', '')
        date_obj = parse_date(modified)
        
        if date_obj:
            date_str = date_obj.isoformat()
            if resource_type == 'WARC':
                warc_dates.append(date_obj)
            else:
                other_dates.append(date_obj)
    
    # Use WARC dates first (earliest)
    if warc_dates:
        earliest = min(warc_dates)
        return earliest.isoformat()
    
    # Fallback to other resource dates
    if other_dates:
        earliest = min(other_dates)
        return earliest.isoformat()
    
    return None


def get_collection_date(record_data: Dict) -> Optional[str]:
    """
    Main function combining filename and resource date extraction.
    Priority:
    1. Extract from filenames (resource names, then record ID)
    2. Use WARC file modification dates
    3. Use other resource modification dates
    
    Returns ISO date string (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS).
    """
    # Priority 1: Extract from filenames
    # Check resource filenames first
    resources = record_data.get('resources', [])
    if isinstance(resources, list):
        for resource in resources:
            if isinstance(resource, dict):
                name = resource.get('name', '')
                date = extract_date_from_filename(name)
                if date:
                    return date
    
    # Check record ID
    record_id = record_data.get('id', '')
    date = extract_date_from_filename(record_id)
    if date:
        return date
    
    # Priority 2: Use WARC file modification dates
    # Priority 3: Use other resource modification dates
    date = extract_date_from_resources(resources)
    if date:
        return date
    
    return None


def should_update_name(record_data: Dict) -> bool:
    """Check if name should be updated (name == id)."""
    name = record_data.get('name', '')
    record_id = record_data.get('id', '')
    return name == record_id


def generate_new_name(domain: str, date: str) -> str:
    """
    Generate new name in format: domain (date)
    Example: microbe.ru (2017-05-14)
    """
    if not domain:
        return ''
    
    # Extract just the date part (YYYY-MM-DD) from ISO datetime if needed
    if 'T' in date:
        date = date.split('T')[0]
    
    return f"{domain} ({date})"


def update_record(record_data: Dict) -> bool:
    """
    Update record with collection date and name if needed.
    Returns True if changes were made.
    """
    if not record_data:
        return False
    
    changed = False
    
    # Extract collection date
    collection_date = get_collection_date(record_data)
    
    # Update "created" field
    if collection_date:
        existing_created = record_data.get('created')
        
        if not existing_created:
            # Add "created" field
            record_data['created'] = collection_date
            changed = True
        else:
            # Update if earlier date found
            existing_date = parse_date(existing_created)
            new_date = parse_date(collection_date)
            
            if existing_date and new_date and new_date < existing_date:
                record_data['created'] = collection_date
                changed = True
    
    # Update name if name == id
    if should_update_name(record_data) and collection_date:
        domain = record_data.get('domain', '')
        if domain:
            new_name = generate_new_name(domain, collection_date)
            if new_name and new_name != record_data.get('name'):
                record_data['name'] = new_name
                changed = True
    
    return changed


def main():
    """Main function to update all records with dates and names."""
    project_root = Path(__file__).resolve().parent.parent.parent
    records_dir = project_root / 'data' / 'records'
    
    if not records_dir.exists():
        logger.error(f"Records directory not found: {records_dir}")
        sys.exit(1)
    
    logger.info("Scanning record files...")
    updated_count = 0
    created_added = 0
    created_updated = 0
    names_updated = 0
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
            
            # Track what changed
            had_created = 'created' in record_data
            old_name = record_data.get('name', '')
            
            # Update record
            if update_record(record_data):
                if save_yaml_file(record_file, record_data):
                    updated_count += 1
                    
                    # Track statistics
                    if not had_created and 'created' in record_data:
                        created_added += 1
                    elif had_created:
                        created_updated += 1
                    
                    if record_data.get('name') != old_name:
                        names_updated += 1
                    
                    logger.debug(f"Updated {record_file.name}")
        except Exception as e:
            logger.error(f"Error processing {record_file}: {e}")
            error_count += 1
    
    logger.info(f"\n✓ Complete!")
    logger.info(f"  Updated: {updated_count} records")
    logger.info(f"  'created' field added: {created_added}")
    logger.info(f"  'created' field updated: {created_updated}")
    logger.info(f"  Names regenerated: {names_updated}")
    logger.info(f"  Errors: {error_count} records")


if __name__ == '__main__':
    main()

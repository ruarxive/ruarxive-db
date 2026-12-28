#!/usr/bin/env python3
"""
Update all collection YAML files with proper records from data/records directory:
records, num_records and storage_paths (the storage folders that hold the files).
"""

import yaml
import logging
import sys
from pathlib import Path
from typing import Dict, List, Optional

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

STORAGE_PREFIXES = (
    'https://cdn.ruarxive.org/public/',
    'https://f001.backblazeb2.com/file/IKPUBLIC/',
)
# Top-level folders with a folder per site: a collection holds the whole folder.
WHOLE_FOLDERS = {'dataportals'}


def storage_paths(records: List[Dict]) -> List[str]:
    """Storage folders with the files of the records, relative to /public/, e.g. webcollect2017/gov/."""
    paths = set()
    for record in records:
        for resource in record.get('resources') or []:
            for prefix in STORAGE_PREFIXES:
                if resource['url'].startswith(prefix):
                    folders = resource['url'][len(prefix):].split('/')[:-1]
                    depth = 1 if folders[:1] and folders[0] in WHOLE_FOLDERS else 2
                    paths.add('/'.join(folders[:depth]) + '/')
    return sorted(paths)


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


def load_records_from_collection(records_dir: Path, collection_slug: str) -> List[Dict]:
    """Load all records from a collection directory."""
    collection_dir = records_dir / collection_slug
    records = []
    
    if not collection_dir.exists():
        logger.warning(f"Collection directory not found: {collection_dir}")
        return records
    
    # Find all YAML files in the collection directory
    yaml_files = list(collection_dir.glob('*.yaml'))
    logger.info(f"Found {len(yaml_files)} record files in {collection_slug}")
    
    for record_file in sorted(yaml_files):
        record_data = load_yaml_file(record_file)
        if not record_data:
            continue
        
        # Extract id, name, and url from record
        record_entry = {
            'id': record_data.get('id', record_file.stem)
        }
        
        # Get name (prefer 'name' field, fallback to id)
        if 'name' in record_data:
            record_entry['name'] = record_data['name']
        else:
            record_entry['name'] = record_entry['id']
        
        # Get url if available
        if 'url' in record_data:
            record_entry['url'] = record_data['url']
        
        # Preserve other fields that might be in the collection records list (like 'status')
        # Check if there are other fields that should be preserved
        for field in ['status', 'status_id', 'created', 'domain']:
            if field in record_data:
                record_entry[field] = record_data[field]
        
        records.append(record_entry)
    
    return records


def update_collection(collection_file: Path, records: List[Dict], paths: List[str]) -> bool:
    """Update a collection file with the provided records."""
    collection_data = load_yaml_file(collection_file)
    if not collection_data:
        logger.warning(f"Could not load collection file: {collection_file}")
        return False
    
    # Update records list
    collection_data['records'] = records
    
    # Update num_records
    collection_data['num_records'] = len(records)
    
    # Update storage_paths, kept right before num_records
    collection_data.pop('storage_paths', None)
    if paths:
        collection_data = {
            key: value
            for field, content in collection_data.items()
            for key, value in ([('storage_paths', paths)] if field == 'num_records' else []) + [(field, content)]
        }
    
    # Save updated collection
    if save_yaml_file(collection_file, collection_data):
        logger.info(f"Updated {collection_file.name}: {len(records)} records")
        return True
    return False


def main():
    """Main function to update all collections from records."""
    project_root = Path(__file__).resolve().parent.parent
    records_dir = project_root / 'data' / 'records'
    collections_dir = project_root / 'data' / 'collections'
    
    if not records_dir.exists():
        logger.error(f"Records directory not found: {records_dir}")
        sys.exit(1)
    
    if not collections_dir.exists():
        logger.error(f"Collections directory not found: {collections_dir}")
        sys.exit(1)
    
    logger.info("Scanning collection directories in records...")
    
    # Get all collection directories
    collection_dirs = [d for d in records_dir.iterdir() if d.is_dir()]
    logger.info(f"Found {len(collection_dirs)} collection directories")
    
    updated_count = 0
    skipped_count = 0
    
    for collection_dir in sorted(collection_dirs):
        collection_slug = collection_dir.name
        collection_file = collections_dir / f"{collection_slug}.yaml"
        
        # Load records for this collection
        records = load_records_from_collection(records_dir, collection_slug)
        
        if not records:
            logger.warning(f"No records found for collection: {collection_slug}")
            skipped_count += 1
            continue
        
        # Check if collection file exists
        if not collection_file.exists():
            logger.warning(f"Collection file not found: {collection_file}, skipping")
            skipped_count += 1
            continue
        
        # Update collection
        paths = storage_paths([load_yaml_file(f) for f in sorted(collection_dir.glob('*.yaml'))])
        if update_collection(collection_file, records, paths):
            updated_count += 1
        else:
            skipped_count += 1
    
    logger.info(f"\n✓ Complete!")
    logger.info(f"  Updated: {updated_count} collections")
    logger.info(f"  Skipped: {skipped_count} collections")
    logger.info(f"  Total processed: {updated_count + skipped_count} collections")


if __name__ == '__main__':
    main()

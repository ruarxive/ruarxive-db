#!/usr/bin/env python3
"""
Update all record files with correct collection names from collection YAML files.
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


def load_collections(collections_dir: Path) -> Dict[str, Dict]:
    """Load all collection files and index by slug."""
    collections = {}
    
    if not collections_dir.exists():
        logger.error(f"Collections directory not found: {collections_dir}")
        return collections
    
    for collection_file in collections_dir.glob('*.yaml'):
        collection_data = load_yaml_file(collection_file)
        if not collection_data:
            continue
        
        slug = collection_data.get('slug') or collection_data.get('id')
        if slug:
            collections[slug] = {
                'id': collection_data.get('id', slug),
                'slug': collection_data.get('slug', slug),
                'name': collection_data.get('name', slug),
            }
    
    logger.info(f"Loaded {len(collections)} collections")
    return collections


def update_record_collection(record_path: Path, collection_slug: str, collections: Dict[str, Dict]) -> bool:
    """Update a record file with the correct collection reference."""
    record_data = load_yaml_file(record_path)
    if not record_data:
        return False
    
    # Check if collection exists
    if collection_slug not in collections:
        logger.warning(f"Collection not found for slug: {collection_slug} (record: {record_path})")
        return False
    
    collection_info = collections[collection_slug]
    
    # Create correct collection reference
    correct_collection = {
        'id': collection_info['id'],
        'slug': collection_info['slug'],
        'name': collection_info['name'],
    }
    
    # Check if update is needed
    current_collection = record_data.get('collection')
    needs_update = False
    
    if not current_collection:
        needs_update = True
    elif not isinstance(current_collection, dict):
        needs_update = True
    else:
        # Check if any field is different
        if (current_collection.get('id') != correct_collection['id'] or
            current_collection.get('slug') != correct_collection['slug'] or
            current_collection.get('name') != correct_collection['name']):
            needs_update = True
    
    if needs_update:
        record_data['collection'] = correct_collection
        if save_yaml_file(record_path, record_data):
            logger.debug(f"Updated collection in {record_path.name}")
            return True
    
    return False


def main():
    """Main function to update all records with correct collection names."""
    project_root = Path(__file__).resolve().parent.parent
    records_dir = project_root / 'data' / 'records'
    collections_dir = project_root / 'data' / 'collections'
    
    if not records_dir.exists():
        logger.error(f"Records directory not found: {records_dir}")
        sys.exit(1)
    
    if not collections_dir.exists():
        logger.error(f"Collections directory not found: {collections_dir}")
        sys.exit(1)
    
    # Load all collections
    logger.info("Loading collections...")
    collections = load_collections(collections_dir)
    
    if not collections:
        logger.error("No collections found!")
        sys.exit(1)
    
    # Process all record files
    logger.info("Scanning record files...")
    updated_count = 0
    skipped_count = 0
    error_count = 0
    
    for collection_dir in sorted(records_dir.iterdir()):
        if not collection_dir.is_dir():
            continue
        
        collection_slug = collection_dir.name
        
        # Skip if collection not found
        if collection_slug not in collections:
            logger.warning(f"Collection not found for directory: {collection_slug}")
            skipped_count += 1
            continue
        
        # Process all YAML files in this collection directory
        record_files = list(collection_dir.glob('*.yaml'))
        logger.info(f"Processing {len(record_files)} records in {collection_slug}...")
        
        for record_file in sorted(record_files):
            try:
                if update_record_collection(record_file, collection_slug, collections):
                    updated_count += 1
            except Exception as e:
                logger.error(f"Error processing {record_file}: {e}")
                error_count += 1
    
    logger.info(f"\n✓ Complete!")
    logger.info(f"  Updated: {updated_count} records")
    logger.info(f"  Skipped: {skipped_count} collections (not found)")
    logger.info(f"  Errors: {error_count} records")


if __name__ == '__main__':
    main()

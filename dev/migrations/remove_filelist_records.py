#!/usr/bin/env python3
"""
Remove all records that reference file_lists and their corresponding file list files.
"""

import yaml
import logging
import sys
from pathlib import Path
from typing import Dict, List, Set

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


def find_records_with_filelists(project_root: Path) -> Set[str]:
    """Find all record IDs that have file_list references."""
    records_dir = project_root / 'data' / 'records'
    record_ids = set()
    
    if not records_dir.exists():
        return record_ids
    
    logger.info("Scanning records for file_list references...")
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        data = load_yaml_file(record_file)
        if not data:
            continue
        
        record_id = data.get('id')
        if not record_id:
            continue
        
        # Check if record has file_list reference
        files_info = data.get('files', {})
        if isinstance(files_info, dict) and 'file_list' in files_info:
            record_ids.add(record_id)
            logger.debug(f"Found record with file_list: {record_id}")
    
    logger.info(f"Found {len(record_ids)} records with file_list references")
    return record_ids


def delete_record_files(project_root: Path, record_ids: Set[str]) -> int:
    """Delete record YAML files."""
    records_dir = project_root / 'data' / 'records'
    deleted_count = 0
    
    if not records_dir.exists():
        return 0
    
    logger.info("Deleting record files...")
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        data = load_yaml_file(record_file)
        if not data:
            continue
        
        record_id = data.get('id')
        if record_id and record_id in record_ids:
            try:
                record_file.unlink()
                deleted_count += 1
                logger.info(f"Deleted record: {record_file}")
            except Exception as e:
                logger.error(f"Error deleting {record_file}: {e}")
    
    logger.info(f"Deleted {deleted_count} record files")
    return deleted_count


def delete_file_list_files(project_root: Path, record_ids: Set[str]) -> int:
    """Delete file list YAML files for deleted records."""
    files_dir = project_root / 'data' / 'files'
    deleted_count = 0
    
    if not files_dir.exists():
        return 0
    
    logger.info("Deleting file list files...")
    
    for file_list in files_dir.glob('*_files.yaml'):
        # Extract record_id from filename (e.g., "record_id_files.yaml" -> "record_id")
        filename = file_list.stem  # Gets filename without extension
        if filename.endswith('_files'):
            record_id = filename[:-6]  # Remove "_files" suffix
            
            if record_id in record_ids:
                try:
                    file_list.unlink()
                    deleted_count += 1
                    logger.debug(f"Deleted file list: {file_list.name}")
                except Exception as e:
                    logger.error(f"Error deleting {file_list}: {e}")
    
    logger.info(f"Deleted {deleted_count} file list files")
    return deleted_count


def delete_all_file_list_files(project_root: Path) -> int:
    """Delete ALL file list YAML files from the files directory."""
    files_dir = project_root / 'data' / 'files'
    deleted_count = 0
    
    if not files_dir.exists():
        return 0
    
    logger.info("Deleting all file list files...")
    
    for file_list in files_dir.glob('*_files.yaml'):
        try:
            file_list.unlink()
            deleted_count += 1
            if deleted_count % 100 == 0:
                logger.info(f"Deleted {deleted_count} file lists...")
        except Exception as e:
            logger.error(f"Error deleting {file_list}: {e}")
    
    logger.info(f"Deleted {deleted_count} file list files")
    return deleted_count


def update_collections(project_root: Path, deleted_record_ids: Set[str]) -> int:
    """Update collections to remove references to deleted records."""
    collections_dir = project_root / 'data' / 'collections'
    updated_count = 0
    
    if not collections_dir.exists():
        return 0
    
    logger.info("Updating collections to remove deleted record references...")
    
    for collection_file in collections_dir.glob('*.yaml'):
        data = load_yaml_file(collection_file)
        if not data:
            continue
        
        changed = False
        
        # Remove deleted records from records list
        if 'records' in data and isinstance(data['records'], list):
            original_count = len(data['records'])
            data['records'] = [
                r for r in data['records']
                if isinstance(r, dict) and r.get('id') not in deleted_record_ids
            ]
            if len(data['records']) != original_count:
                changed = True
                # Update num_records
                data['num_records'] = len(data['records'])
        
        # Remove deleted records from record_ids list (if it exists)
        if 'record_ids' in data and isinstance(data['record_ids'], list):
            original_count = len(data['record_ids'])
            data['record_ids'] = [
                r_id for r_id in data['record_ids']
                if r_id not in deleted_record_ids
            ]
            if len(data['record_ids']) != original_count:
                changed = True
        
        if changed:
            if save_yaml_file(collection_file, data):
                updated_count += 1
                logger.info(f"Updated collection: {collection_file.name}")
    
    logger.info(f"Updated {updated_count} collections")
    return updated_count


def main():
    """Main function to remove records with file_list references."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    logger.info("=" * 60)
    logger.info("Removing Records with File List References")
    logger.info("=" * 60)
    
    # Find all records with file_list references
    record_ids = find_records_with_filelists(project_root)
    
    if record_ids:
        logger.info(f"Found {len(record_ids)} records to delete:")
        for record_id in sorted(list(record_ids))[:20]:  # Show first 20
            logger.info(f"  - {record_id}")
        if len(record_ids) > 20:
            logger.info(f"  ... and {len(record_ids) - 20} more")
        
        # Confirm deletion
        logger.warning(f"\nThis will delete {len(record_ids)} records and their file lists.")
        logger.warning("Proceeding with deletion...")
        
        # Delete record files
        deleted_records = delete_record_files(project_root, record_ids)
        
        # Update collections
        updated_collections = update_collections(project_root, record_ids)
    else:
        logger.info("No records with file_list references found")
        deleted_records = 0
        updated_collections = 0
    
    # Delete ALL file list files (user requested to remove all files from files dir)
    logger.warning("\nDeleting ALL file list files from data/files directory...")
    deleted_file_lists = delete_all_file_list_files(project_root)
    
    logger.info("=" * 60)
    logger.info("✓ Removal complete!")
    logger.info(f"  Records deleted: {deleted_records}")
    logger.info(f"  File lists deleted: {deleted_file_lists}")
    logger.info(f"  Collections updated: {updated_collections}")
    logger.info("=" * 60)
    
    return 0


if __name__ == '__main__':
    sys.exit(main())

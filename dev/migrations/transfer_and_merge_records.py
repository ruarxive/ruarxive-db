#!/usr/bin/env python3
"""
Transfer records from data/prepared to data/records and merge mergeable records.

This script:
1. Loads existing records from data/records
2. Normalizes domains (removes date/hash suffixes)
3. Detects mergeable records (same normalized domain, collection, URL)
4. Merges records by appending resources and deduplicating
5. Transfers records to data/records
"""

import logging
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

try:
    import yaml
except ImportError:
    print("Error: pyyaml is required. Install with: pip install pyyaml")
    sys.exit(1)

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))
from generate_yaml import sanitize_slug

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def normalize_domain(domain: str) -> str:
    """
    Normalize domain by removing date/hash suffixes and file extensions.
    
    Examples:
    - frprf.ru-2017-06-28-b7e07cb1 -> frprf.ru
    - example.com-20170628 -> example.com
    - domain.tld.7z -> domain.tld
    """
    if not domain:
        return ''
    
    domain = domain.strip().lower()
    
    # Remove file extensions
    for ext in ['.7z', '.tar.gz', '.tar', '.zip', '.gz']:
        if domain.endswith(ext):
            domain = domain[:-len(ext)]
            break
    
    # Remove date patterns: -YYYY-MM-DD, -YYYYMMDD, _YYYY-MM-DD
    domain = re.sub(r'[-_](\d{4}-\d{2}-\d{2}|\d{8})', '', domain)
    
    # Remove hash suffixes: -hex_hash (6-32 hex chars), -alphanumeric_hash
    # Pattern: - followed by alphanumeric string of 6-32 chars at the end
    domain = re.sub(r'-[a-f0-9]{6,32}$', '', domain)
    domain = re.sub(r'-[a-z0-9]{6,32}$', '', domain)
    
    # Remove trailing dashes/underscores
    domain = domain.rstrip('-_')
    
    return domain


def get_record_key(record: Dict) -> Tuple[str, str, Optional[str]]:
    """
    Get merge key for a record: (normalized_domain, collection_slug, url).
    Returns tuple for use as dictionary key.
    """
    # Get normalized domain
    domain = record.get('domain', '')
    normalized_domain = normalize_domain(domain) if domain else ''
    
    # Get collection slug
    collection_slug = ''
    if 'collection' in record:
        collection = record['collection']
        if isinstance(collection, dict):
            collection_slug = collection.get('slug', '')
        elif isinstance(collection, str):
            collection_slug = collection
    
    # Get URL
    url = record.get('url', '')
    
    return (normalized_domain, collection_slug, url or None)


def is_mergeable(record1: Dict, record2: Dict) -> bool:
    """Check if two records are mergeable."""
    key1 = get_record_key(record1)
    key2 = get_record_key(record2)
    
    # Must have same normalized domain and collection
    if key1[0] != key2[0] or key1[1] != key2[1]:
        return False
    
    # If both have URLs, they must match
    if key1[2] and key2[2]:
        return key1[2] == key2[2]
    
    # If at least one has no URL, still mergeable if domain and collection match
    return True


def deduplicate_resources(resources: List[Dict]) -> List[Dict]:
    """Remove duplicate resources by URL."""
    seen_urls = set()
    unique_resources = []
    
    for resource in resources:
        url = resource.get('url', '')
        if url and url in seen_urls:
            continue
        if url:
            seen_urls.add(url)
        unique_resources.append(resource)
    
    return unique_resources


def merge_records(existing: Dict, new: Dict) -> Dict:
    """
    Merge two records. Keep existing record as base, append resources from new.
    """
    merged = existing.copy()
    
    # Merge resources
    existing_resources = existing.get('resources', [])
    new_resources = new.get('resources', [])
    all_resources = existing_resources + new_resources
    merged['resources'] = deduplicate_resources(all_resources)
    
    # Update domain if new one is more normalized (shorter, cleaner)
    existing_domain = existing.get('domain', '')
    new_domain = new.get('domain', '')
    if new_domain:
        existing_norm = normalize_domain(existing_domain)
        new_norm = normalize_domain(new_domain)
        # Use the more normalized one (shorter, or new if existing is empty)
        if not existing_domain or (new_norm and len(new_norm) < len(existing_norm)):
            merged['domain'] = new_domain
        elif existing_norm == new_norm and not existing_domain:
            merged['domain'] = new_domain
    
    # Update URL if missing in existing
    if not merged.get('url') and new.get('url'):
        merged['url'] = new['url']
    
    # Update name if new one is better (contains domain)
    existing_name = existing.get('name', '')
    new_name = new.get('name', '')
    if new_name and '.' in new_name and (not existing_name or '.' not in existing_name):
        # New name looks like it contains a domain
        merged['name'] = new_name
    
    return merged


def load_existing_records(records_dir: Path) -> Dict[Tuple[str, str, Optional[str]], Dict]:
    """
    Load all existing records from data/records and index by merge key.
    Returns: {(normalized_domain, collection_slug, url): record}
    """
    logger.info(f"Loading existing records from {records_dir}...")
    
    records_index = {}
    record_count = 0
    
    # Scan all collection subdirectories
    for collection_dir in records_dir.iterdir():
        if not collection_dir.is_dir():
            continue
        
        for record_file in collection_dir.glob('*.yaml'):
            try:
                with open(record_file, 'r', encoding='utf-8') as f:
                    record = yaml.safe_load(f)
                    if record:
                        key = get_record_key(record)
                        # Store with file path for later reference
                        record['_file_path'] = record_file
                        records_index[key] = record
                        record_count += 1
            except Exception as e:
                logger.warning(f"Error loading {record_file}: {e}")
                continue
    
    logger.info(f"Loaded {record_count} existing records")
    return records_index


def load_prepared_records(prepared_dir: Path) -> Dict[str, List[Dict]]:
    """Load all records from data/prepared organized by collection."""
    logger.info(f"Loading prepared records from {prepared_dir}...")
    
    collections = defaultdict(list)
    record_count = 0
    
    for collection_dir in prepared_dir.iterdir():
        if not collection_dir.is_dir():
            continue
        
        collection_slug = collection_dir.name
        
        for record_file in collection_dir.glob('*.yaml'):
            try:
                with open(record_file, 'r', encoding='utf-8') as f:
                    record = yaml.safe_load(f)
                    if record:
                        record['_file_path'] = record_file
                        collections[collection_slug].append(record)
                        record_count += 1
            except Exception as e:
                logger.warning(f"Error loading {record_file}: {e}")
                continue
    
    logger.info(f"Loaded {record_count} prepared records from {len(collections)} collections")
    return collections


def ensure_unique_id(record_id: str, collection_dir: Path) -> str:
    """Ensure record ID is unique in collection directory, add suffix if needed."""
    target_file = collection_dir / f"{record_id}.yaml"
    if not target_file.exists():
        return record_id
    
    # ID exists, add suffix
    base_id = record_id
    counter = 1
    while target_file.exists():
        record_id = f"{base_id}-{counter}"
        target_file = collection_dir / f"{record_id}.yaml"
        counter += 1
    
    return record_id


def transfer_record(record: Dict, target_dir: Path, existing_index: Dict) -> Tuple[bool, Optional[str]]:
    """
    Transfer a record to data/records, merging if mergeable record exists.
    Returns: (was_merged, record_id)
    """
    key = get_record_key(record)
    
    # Check if mergeable record exists
    if key in existing_index:
        existing_record = existing_index[key]
        logger.info(f"Merging record {record.get('id')} with existing {existing_record.get('id')}")
        
        # Merge records
        merged = merge_records(existing_record, record)
        
        # Save merged record
        existing_file = existing_record['_file_path']
        with open(existing_file, 'w', encoding='utf-8') as f:
            # Remove internal _file_path before saving
            merged_save = {k: v for k, v in merged.items() if k != '_file_path'}
            yaml.dump(merged_save, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        
        # Update index with merged record for potential future merges
        merged['_file_path'] = existing_file
        existing_index[key] = merged
        
        return (True, existing_record.get('id'))
    
    # No mergeable record, transfer as new
    collection_slug = ''
    if 'collection' in record:
        collection = record['collection']
        if isinstance(collection, dict):
            collection_slug = collection.get('slug', '')
        elif isinstance(collection, str):
            collection_slug = collection
    
    if not collection_slug:
        logger.warning(f"Record {record.get('id')} has no collection, skipping")
        return (False, None)
    
    # Create collection directory
    collection_dir = target_dir / collection_slug
    collection_dir.mkdir(parents=True, exist_ok=True)
    
    # Ensure unique ID
    record_id = record.get('id', 'unknown')
    record_id = ensure_unique_id(record_id, collection_dir)
    
    # Save record
    target_file = collection_dir / f"{record_id}.yaml"
    record_save = {k: v for k, v in record.items() if k != '_file_path'}
    record_save['id'] = record_id  # Update ID if it was changed
    
    with open(target_file, 'w', encoding='utf-8') as f:
        yaml.dump(record_save, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    
    logger.info(f"Transferred record {record_id} to {target_file}")
    return (False, record_id)


def main():
    """Main processing function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    prepared_dir = project_root / 'data' / 'prepared'
    records_dir = project_root / 'data' / 'records'
    
    if not prepared_dir.exists():
        logger.error(f"Prepared directory not found: {prepared_dir}")
        sys.exit(1)
    
    # Create records directory if needed
    records_dir.mkdir(parents=True, exist_ok=True)
    
    # Step 1: Load existing records
    logger.info("Step 1: Loading existing records...")
    existing_index = load_existing_records(records_dir)
    
    # Step 2: Load prepared records
    logger.info("Step 2: Loading prepared records...")
    prepared_collections = load_prepared_records(prepared_dir)
    
    # Step 3: Transfer and merge records
    logger.info("Step 3: Transferring and merging records...")
    merged_count = 0
    transferred_count = 0
    
    for collection_slug, records in prepared_collections.items():
        logger.info(f"  Processing collection: {collection_slug} ({len(records)} records)")
        for record in records:
            was_merged, record_id = transfer_record(record, records_dir, existing_index)
            if was_merged:
                merged_count += 1
            elif record_id:
                transferred_count += 1
                # Add to index for potential future merges
                key = get_record_key(record)
                record['_file_path'] = records_dir / collection_slug / f"{record_id}.yaml"
                existing_index[key] = record
    
    logger.info(f"\n✓ Complete!")
    logger.info(f"  Merged: {merged_count} records")
    logger.info(f"  Transferred: {transferred_count} new records")
    logger.info(f"  Total processed: {merged_count + transferred_count} records")


if __name__ == '__main__':
    main()

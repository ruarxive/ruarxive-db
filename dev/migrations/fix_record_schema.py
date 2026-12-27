#!/usr/bin/env python3
"""
Fix record schema and convert file paths to URLs.
Review and fix newly added records to match existing schema,
convert file paths to CDN URLs, and ensure YAML consistency.
"""

import yaml
import logging
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional
from urllib.parse import urlparse
from collections import defaultdict

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def sanitize_slug(text: str) -> str:
    """Create a filesystem-safe slug from text."""
    if not text:
        return 'unknown'
    slug = text.lower().strip()
    slug = slug.replace(' ', '_')
    slug = slug.replace('/', '_')
    slug = slug.replace('\\', '_')
    slug = ''.join(c for c in slug if c.isalnum() or c in ['_', '-'])
    if len(slug) > 100:
        slug = slug[:100]
    return slug


def convert_path_to_url(path: str) -> str:
    """
    Convert file path to CDN URL.
    Replace /pool2/archive with https://cdn.ruarxive.org
    """
    if path and path.startswith('/pool2/archive'):
        # Replace /pool2/archive with https://cdn.ruarxive.org
        url = path.replace('/pool2/archive', 'https://cdn.ruarxive.org', 1)
        return url
    return path  # Keep as-is if not matching pattern


def is_valid_url(url: str) -> bool:
    """Check if URL is valid (has a proper domain, not a filename)."""
    if not url:
        return False
    try:
        parsed = urlparse(url)
        # Check if it has a netloc (domain) and looks like a valid URL
        if parsed.netloc and '.' in parsed.netloc:
            netloc = parsed.netloc.lower()
            
            # Check for common file extensions that indicate it's a filename, not a domain
            file_extensions = ['.7z', '.zip', '.txt', '.pdf', '.doc', '.xls', '.csv', '.json', '.yaml', '.mp4', '.gz', '.tar']
            if any(netloc.endswith(ext) for ext in file_extensions):
                return False
            
            # Check if it looks like a filename (single word before extension)
            if '.' in netloc:
                parts = netloc.split('.')
                # If it's just one or two parts and the first part is short, it's likely a filename
                if len(parts) <= 2:
                    # Check if first part looks like a filename (short, no subdomain structure)
                    if len(parts[0]) < 4 or not any(c.isalpha() for c in parts[0]):
                        return False
                
                # Check if it has a valid domain structure (at least 2 parts, with TLD-like ending)
                if len(parts) >= 2:
                    # Last part should look like a TLD (2-4 chars, mostly letters)
                    tld = parts[-1]
                    if len(tld) < 2 or len(tld) > 4 or not tld.isalpha():
                        # Might be a file extension
                        return False
                    # First part should be substantial (not just 1-2 chars)
                    if len(parts[0]) < 2:
                        return False
            
            return True
        # Also check if it's a valid domain without scheme
        if '.' in url and not url.startswith('/') and not url.startswith('http'):
            parts = url.split('.')
            if len(parts) >= 2 and len(parts[0]) >= 2:
                # Check for file extensions
                if any(url.lower().endswith(ext) for ext in file_extensions):
                    return False
                return True
    except Exception:
        pass
    return False


def load_yaml_file(file_path: Path) -> Optional[Dict]:
    """Load YAML file safely."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.warning(f"Error loading {file_path}: {e}")
        return None


def save_yaml_file(file_path: Path, data: Dict) -> bool:
    """Save YAML file safely."""
    try:
        with open(file_path, 'w', encoding='utf-8') as f:
            yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        return True
    except Exception as e:
        logger.error(f"Error saving {file_path}: {e}")
        return False


def fix_file_list(file_path: Path) -> bool:
    """
    Fix file list YAML:
    - Convert path fields from /pool2/archive to https://cdn.ruarxive.org
    - Remove incorrect directory field from file entries
    """
    data = load_yaml_file(file_path)
    if not data:
        return False
    
    changed = False
    
    # Process files list
    if 'files' in data and isinstance(data['files'], list):
        for file_entry in data['files']:
            if not isinstance(file_entry, dict):
                continue
            
            # Convert path to URL
            if 'path' in file_entry:
                old_path = file_entry['path']
                new_path = convert_path_to_url(old_path)
                if new_path != old_path:
                    file_entry['path'] = new_path
                    changed = True
            
            # Remove directory field (it's incorrect - contains full path)
            if 'directory' in file_entry:
                del file_entry['directory']
                changed = True
    
    if changed:
        if save_yaml_file(file_path, data):
            logger.info(f"Fixed file list: {file_path.name}")
            return True
        else:
            return False
    
    return False


def fix_record(record_path: Path, collections: Dict[str, Dict]) -> bool:
    """
    Fix record YAML:
    - Add/update collection reference from source_directory
    - Fix invalid URLs
    - Ensure required fields are present
    """
    data = load_yaml_file(record_path)
    if not data:
        return False
    
    changed = False
    
    # Get source_directory from files
    source_dirs = []
    if 'files' in data and isinstance(data['files'], dict):
        source_dirs = data['files'].get('source_directories', [])
    
    # Determine collection from source_directory
    collection_id = None
    if source_dirs:
        # Use first source_directory as collection
        source_dir = source_dirs[0].split('/')[0]  # Get base directory
        collection_id = sanitize_slug(source_dir)
    
    # Add/update collection reference
    if collection_id and collection_id in collections:
        collection = collections[collection_id]
        collection_ref = {
            'id': collection.get('id', collection_id),
            'slug': collection.get('slug', collection_id),
            'name': collection.get('name', collection_id.replace('_', ' ').title()),
        }
        
        if 'collection' not in data or data['collection'] != collection_ref:
            data['collection'] = collection_ref
            changed = True
    
    # Fix invalid URLs
    if 'url' in data:
        url = data['url']
        if url and not is_valid_url(url):
            # Remove invalid URL
            logger.warning(f"Removing invalid URL from {record_path.name}: {url}")
            del data['url']
            changed = True
            # Also remove domain if it was derived from invalid URL
            if 'domain' in data and data['domain'] == url.replace('https://', '').replace('http://', ''):
                del data['domain']
                changed = True
    
    # Ensure domain is valid if URL exists
    if 'url' in data and 'domain' in data:
        url = data['url']
        domain = data['domain']
        if url and is_valid_url(url):
            parsed = urlparse(url)
            if parsed.netloc:
                correct_domain = parsed.netloc
                if correct_domain.startswith('www.'):
                    correct_domain = correct_domain[4:]
                if domain != correct_domain:
                    data['domain'] = correct_domain
                    changed = True
    
    # Reorder fields to match schema (id, name, url, domain first)
    if changed:
        ordered_data = {}
        # Add required fields first
        if 'id' in data:
            ordered_data['id'] = data['id']
        if 'name' in data:
            ordered_data['name'] = data['name']
        if 'url' in data:
            ordered_data['url'] = data['url']
        if 'domain' in data:
            ordered_data['domain'] = data['domain']
        
        # Add other fields
        for key, value in data.items():
            if key not in ordered_data:
                ordered_data[key] = value
        
        data = ordered_data
    
    if changed:
        if save_yaml_file(record_path, data):
            logger.info(f"Fixed record: {record_path.name}")
            return True
        else:
            return False
    
    return False


def fix_collection(collection_path: Path, records: Dict[str, Dict]) -> bool:
    """
    Fix collection YAML:
    - Convert record_ids to records list with summaries
    - Rename num_datasets to num_records
    - Remove invalid URLs from records list
    """
    data = load_yaml_file(collection_path)
    if not data:
        return False
    
    changed = False
    
    # Rename num_datasets to num_records
    if 'num_datasets' in data:
        data['num_records'] = data['num_datasets']
        del data['num_datasets']
        changed = True
    
    # Convert record_ids to records list
    if 'record_ids' in data:
        record_ids = data['record_ids']
        if isinstance(record_ids, list):
            records_list = []
            for record_id in record_ids:
                if record_id in records:
                    record = records[record_id]
                    record_summary = {
                        'id': record_id,
                        'name': record.get('name', record_id),
                    }
                    # Only add URL if it's valid
                    if 'url' in record:
                        url = record['url']
                        if url and is_valid_url(url):
                            record_summary['url'] = url
                    if 'status' in record:
                        record_summary['status'] = record['status']
                    records_list.append(record_summary)
                else:
                    # Record not found, create minimal summary
                    records_list.append({
                        'id': record_id,
                        'name': record_id,
                    })
            
            data['records'] = records_list
            del data['record_ids']
            changed = True
    
    # Fix existing records list - remove invalid URLs and regenerate from records dict
    if 'records' in data and isinstance(data['records'], list):
        # Get record IDs from existing records list
        record_ids_from_list = [r.get('id') for r in data['records'] if isinstance(r, dict) and 'id' in r]
        
        # Regenerate records list from current records dictionary
        records_list = []
        for record_id in record_ids_from_list:
            if record_id in records:
                record = records[record_id]
                record_summary = {
                    'id': record_id,
                    'name': record.get('name', record_id),
                }
                # Only add URL if it's valid
                if 'url' in record:
                    url = record['url']
                    if url and is_valid_url(url):
                        record_summary['url'] = url
                if 'status' in record:
                    record_summary['status'] = record['status']
                records_list.append(record_summary)
            else:
                # Record not found, keep existing summary but remove invalid URL
                existing_summary = next((r for r in data['records'] if isinstance(r, dict) and r.get('id') == record_id), None)
                if existing_summary:
                    record_summary = existing_summary.copy()
                    if 'url' in record_summary:
                        url = record_summary['url']
                        if url and not is_valid_url(url):
                            del record_summary['url']
                    records_list.append(record_summary)
                else:
                    records_list.append({
                        'id': record_id,
                        'name': record_id,
                    })
        
        # Check if records list changed
        if records_list != data['records']:
            data['records'] = records_list
            changed = True
        
        # Update num_records if we have records list
        if data.get('num_records', 0) != len(data['records']):
            data['num_records'] = len(data['records'])
            changed = True
    
    if changed:
        if save_yaml_file(collection_path, data):
            logger.info(f"Fixed collection: {collection_path.name}")
            return True
        else:
            return False
    
    return False


def load_all_collections(project_root: Path) -> Dict[str, Dict]:
    """Load all collection YAML files."""
    collections = {}
    collections_dir = project_root / 'data' / 'collections'
    
    if not collections_dir.exists():
        return collections
    
    for collection_file in collections_dir.glob('*.yaml'):
        data = load_yaml_file(collection_file)
        if data and 'id' in data:
            collection_id = data['id']
            collections[collection_id] = data
    
    logger.info(f"Loaded {len(collections)} collections")
    return collections


def load_all_records(project_root: Path) -> Dict[str, Dict]:
    """Load all record YAML files."""
    records = {}
    records_dir = project_root / 'data' / 'records'
    
    if not records_dir.exists():
        return records
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        data = load_yaml_file(record_file)
        if data and 'id' in data:
            record_id = data['id']
            records[record_id] = data
    
    logger.info(f"Loaded {len(records)} records")
    return records


def validate_file_list(file_path: Path) -> List[str]:
    """Validate file list and return list of issues."""
    issues = []
    data = load_yaml_file(file_path)
    
    if not data:
        return ["Could not load file"]
    
    if 'files' in data and isinstance(data['files'], list):
        for i, file_entry in enumerate(data['files']):
            if not isinstance(file_entry, dict):
                continue
            
            # Check for directory field (should not exist)
            if 'directory' in file_entry:
                issues.append(f"File {i}: has 'directory' field (should be removed)")
            
            # Check for paths starting with /pool2/archive (should be converted)
            if 'path' in file_entry:
                path = file_entry['path']
                if path and path.startswith('/pool2/archive'):
                    issues.append(f"File {i}: path still starts with /pool2/archive: {path[:50]}...")
    
    return issues


def validate_record(record_path: Path, collections: Dict[str, Dict]) -> List[str]:
    """Validate record and return list of issues."""
    issues = []
    data = load_yaml_file(record_path)
    
    if not data:
        return ["Could not load file"]
    
    # Check for collection reference
    if 'collection' not in data:
        issues.append("Missing 'collection' reference")
    elif not isinstance(data['collection'], dict):
        issues.append("'collection' is not a dict")
    else:
        coll = data['collection']
        if 'id' not in coll or 'slug' not in coll or 'name' not in coll:
            issues.append("'collection' missing required fields (id, slug, name)")
    
    # Check for invalid URLs
    if 'url' in data:
        url = data['url']
        if url and not is_valid_url(url):
            issues.append(f"Invalid URL: {url}")
    
    return issues


def validate_collection(collection_path: Path, records: Dict[str, Dict]) -> List[str]:
    """Validate collection and return list of issues."""
    issues = []
    data = load_yaml_file(collection_path)
    
    if not data:
        return ["Could not load file"]
    
    # Check for record_ids (should be records)
    if 'record_ids' in data:
        issues.append("Has 'record_ids' field (should be 'records')")
    
    # Check for num_datasets (should be num_records)
    if 'num_datasets' in data:
        issues.append("Has 'num_datasets' field (should be 'num_records')")
    
    # Check records list structure
    if 'records' in data:
        if not isinstance(data['records'], list):
            issues.append("'records' is not a list")
        else:
            for i, record in enumerate(data['records']):
                if not isinstance(record, dict):
                    issues.append(f"Record {i}: not a dict")
                elif 'id' not in record:
                    issues.append(f"Record {i}: missing 'id' field")
    
    return issues


def run_validation(project_root: Path) -> Dict[str, Any]:
    """Run validation on all files and return statistics."""
    logger.info("\nRunning validation...")
    
    collections = load_all_collections(project_root)
    records = load_all_records(project_root)
    
    validation_results = {
        'file_lists': {'total': 0, 'issues': 0, 'details': []},
        'records': {'total': 0, 'issues': 0, 'details': []},
        'collections': {'total': 0, 'issues': 0, 'details': []},
    }
    
    # Validate file lists
    files_dir = project_root / 'data' / 'files'
    if files_dir.exists():
        for file_list in files_dir.glob('*_files.yaml'):
            validation_results['file_lists']['total'] += 1
            issues = validate_file_list(file_list)
            if issues:
                validation_results['file_lists']['issues'] += 1
                validation_results['file_lists']['details'].append({
                    'file': file_list.name,
                    'issues': issues
                })
    
    # Validate records
    records_dir = project_root / 'data' / 'records'
    if records_dir.exists():
        for record_file in records_dir.rglob('*.yaml'):
            if record_file.name.endswith('_files.yaml'):
                continue
            
            validation_results['records']['total'] += 1
            issues = validate_record(record_file, collections)
            if issues:
                validation_results['records']['issues'] += 1
                validation_results['records']['details'].append({
                    'file': str(record_file.relative_to(project_root)),
                    'issues': issues
                })
    
    # Validate collections
    collections_dir = project_root / 'data' / 'collections'
    if collections_dir.exists():
        for collection_file in collections_dir.glob('*.yaml'):
            validation_results['collections']['total'] += 1
            issues = validate_collection(collection_file, records)
            if issues:
                validation_results['collections']['issues'] += 1
                validation_results['collections']['details'].append({
                    'file': collection_file.name,
                    'issues': issues
                })
    
    return validation_results


def main():
    """Main function to fix all records, file lists, and collections."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    logger.info("=" * 60)
    logger.info("Fixing Record Schema and Converting File Paths")
    logger.info("=" * 60)
    
    # Load all collections and records
    logger.info("Loading collections and records...")
    collections = load_all_collections(project_root)
    records = load_all_records(project_root)
    
    # Process file lists
    logger.info("\nProcessing file lists...")
    files_dir = project_root / 'data' / 'files'
    file_list_count = 0
    file_list_fixed = 0
    
    if files_dir.exists():
        for file_list in files_dir.glob('*_files.yaml'):
            file_list_count += 1
            if fix_file_list(file_list):
                file_list_fixed += 1
    
    logger.info(f"Processed {file_list_count} file lists, fixed {file_list_fixed}")
    
    # Process records
    logger.info("\nProcessing records...")
    records_dir = project_root / 'data' / 'records'
    record_count = 0
    record_fixed = 0
    
    if records_dir.exists():
        for record_file in records_dir.rglob('*.yaml'):
            if record_file.name.endswith('_files.yaml'):
                continue
            
            record_count += 1
            if fix_record(record_file, collections):
                record_fixed += 1
    
    logger.info(f"Processed {record_count} records, fixed {record_fixed}")
    
    # Reload records after fixing them to get updated data
    logger.info("Reloading records after fixes...")
    records = load_all_records(project_root)
    
    # Process collections
    logger.info("\nProcessing collections...")
    collections_dir = project_root / 'data' / 'collections'
    collection_count = 0
    collection_fixed = 0
    
    if collections_dir.exists():
        for collection_file in collections_dir.glob('*.yaml'):
            collection_count += 1
            if fix_collection(collection_file, records):
                collection_fixed += 1
    
    logger.info(f"Processed {collection_count} collections, fixed {collection_fixed}")
    
    # Run validation
    validation_results = run_validation(project_root)
    
    logger.info("=" * 60)
    logger.info("✓ Fix complete!")
    logger.info(f"  File lists: {file_list_fixed}/{file_list_count} fixed")
    logger.info(f"  Records: {record_fixed}/{record_count} fixed")
    logger.info(f"  Collections: {collection_fixed}/{collection_count} fixed")
    logger.info("\nValidation Results:")
    logger.info(f"  File lists: {validation_results['file_lists']['issues']}/{validation_results['file_lists']['total']} with issues")
    logger.info(f"  Records: {validation_results['records']['issues']}/{validation_results['records']['total']} with issues")
    logger.info(f"  Collections: {validation_results['collections']['issues']}/{validation_results['collections']['total']} with issues")
    
    # Log details for files with issues
    if validation_results['file_lists']['details']:
        logger.warning(f"\nFile lists with issues ({len(validation_results['file_lists']['details'])}):")
        for detail in validation_results['file_lists']['details'][:10]:  # Show first 10
            logger.warning(f"  {detail['file']}: {', '.join(detail['issues'][:3])}")
    
    if validation_results['records']['details']:
        logger.warning(f"\nRecords with issues ({len(validation_results['records']['details'])}):")
        for detail in validation_results['records']['details'][:10]:  # Show first 10
            logger.warning(f"  {detail['file']}: {', '.join(detail['issues'][:3])}")
    
    if validation_results['collections']['details']:
        logger.warning(f"\nCollections with issues ({len(validation_results['collections']['details'])}):")
        for detail in validation_results['collections']['details'][:10]:  # Show first 10
            logger.warning(f"  {detail['file']}: {', '.join(detail['issues'][:3])}")
    
    logger.info("=" * 60)
    
    return 0


if __name__ == '__main__':
    sys.exit(main())

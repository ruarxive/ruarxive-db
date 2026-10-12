#!/usr/bin/env python3
"""
Validate YAML database structure and reference consistency.
"""

import yaml
import json
import sys
from pathlib import Path
from typing import Dict, List, Set, Any
from collections import defaultdict


def load_yaml_file(file_path: Path) -> Dict:
    """Load YAML file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def validate_collections(collections_dir: Path, records_dir: Path) -> Dict[str, Any]:
    """Validate collection YAML files."""
    errors = []
    warnings = []
    stats = {
        'total': 0,
        'valid': 0,
        'missing_records': 0,
    }
    
    collection_files = list(collections_dir.glob('*.yaml'))
    stats['total'] = len(collection_files)
    
    # Load all record IDs (using rglob to handle subdirectories)
    record_ids = set()
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        record_data = load_yaml_file(record_file)
        if 'id' in record_data:
            record_ids.add(record_data['id'])
    
    for collection_file in collection_files:
        try:
            collection = load_yaml_file(collection_file)
            
            # Check required fields
            required_fields = ['id', 'slug', 'name']
            for field in required_fields:
                if field not in collection:
                    errors.append(f"{collection_file.name}: Missing required field '{field}'")
                    continue
            
            # Check record references
            if 'records' in collection:
                for record_ref in collection['records']:
                    if 'id' in record_ref:
                        record_id = record_ref['id']
                        if record_id not in record_ids:
                            warnings.append(f"{collection_file.name}: Referenced record {record_id} not found")
                            stats['missing_records'] += 1
            
            stats['valid'] += 1
            
        except Exception as e:
            errors.append(f"{collection_file.name}: Error loading - {e}")
    
    return {
        'errors': errors,
        'warnings': warnings,
        'stats': stats,
    }


def validate_records(records_dir: Path, collections_dir: Path, metadata_dir: Path) -> Dict[str, Any]:
    """Validate record YAML files."""
    errors = []
    warnings = []
    stats = {
        'total': 0,
        'valid': 0,
        'missing_collections': 0,
        'missing_metadata': 0,
    }
    
    record_files = [f for f in records_dir.rglob('*.yaml') if not f.name.endswith('_files.yaml')]
    stats['total'] = len(record_files)
    
    # Load collection IDs
    collection_ids = set()
    for collection_file in collections_dir.glob('*.yaml'):
        collection_data = load_yaml_file(collection_file)
        if 'id' in collection_data:
            collection_ids.add(collection_data['id'])
    
    # Load metadata IDs (now using slug-based IDs with prefixes)
    metadata_ids = {
        'status': set(),
        'resource_type': set(),
        'format': set(),
        'reason': set(),
        'source': set(),
    }
    
    for metadata_file in metadata_dir.glob('*.yaml'):
        metadata_data = load_yaml_file(metadata_file)
        if 'items' in metadata_data:
            for item in metadata_data['items']:
                if 'id' in item:
                    item_id = item['id']
                    # Map file names to metadata types
                    if metadata_file.name == 'status.yaml':
                        metadata_ids['status'].add(item_id)
                    elif metadata_file.name == 'resource_types.yaml':
                        metadata_ids['resource_type'].add(item_id)
                    elif metadata_file.name == 'formats.yaml':
                        metadata_ids['format'].add(item_id)
                    elif metadata_file.name == 'reasons.yaml':
                        metadata_ids['reason'].add(item_id)
                    elif metadata_file.name == 'sources.yaml':
                        metadata_ids['source'].add(item_id)
    
    for record_file in record_files:
        try:
            record = load_yaml_file(record_file)
            
            # Check required fields
            if 'id' not in record:
                errors.append(f"{record_file.name}: Missing required field 'id'")
                continue
            
            if 'name' not in record:
                errors.append(f"{record_file.name}: Missing required field 'name'")
                continue
            
            # Check collection reference
            if 'collection' in record:
                coll = record['collection']
                if isinstance(coll, dict) and 'id' in coll:
                    coll_id = coll['id']
                    if coll_id not in collection_ids:
                        warnings.append(f"{record_file.name}: Referenced collection {coll_id} not found")
                        stats['missing_collections'] += 1
            
            # Check metadata references (now using slug-based IDs)
            if 'status_id' in record:
                status_id = record['status_id']
                if status_id not in metadata_ids['status']:
                    warnings.append(f"{record_file.name}: Referenced status '{status_id}' not found")
                    stats['missing_metadata'] += 1
            
            if 'resource_type_id' in record:
                rt_id = record['resource_type_id']
                if rt_id not in metadata_ids['resource_type']:
                    warnings.append(f"{record_file.name}: Referenced resource_type '{rt_id}' not found")
                    stats['missing_metadata'] += 1
            
            if 'format_id' in record:
                format_id = record['format_id']
                if format_id not in metadata_ids['format']:
                    warnings.append(f"{record_file.name}: Referenced format '{format_id}' not found")
                    stats['missing_metadata'] += 1
            
            if 'reason_id' in record:
                reason_id = record['reason_id']
                if reason_id not in metadata_ids['reason']:
                    warnings.append(f"{record_file.name}: Referenced reason '{reason_id}' not found")
                    stats['missing_metadata'] += 1
            
            if 'source' in record and isinstance(record['source'], dict):
                if 'id' in record['source']:
                    source_id = record['source']['id']
                    if source_id not in metadata_ids['source']:
                        warnings.append(f"{record_file.name}: Referenced source '{source_id}' not found")
                        stats['missing_metadata'] += 1
            
            stats['valid'] += 1
            
        except Exception as e:
            errors.append(f"{record_file.name}: Error loading - {e}")
    
    return {
        'errors': errors,
        'warnings': warnings,
        'stats': stats,
    }


def validate_file_lists(files_dir: Path, records_dir: Path) -> Dict[str, Any]:
    """Validate file list YAML files."""
    errors = []
    warnings = []
    stats = {
        'total': 0,
        'valid': 0,
        'missing_records': 0,
    }
    
    file_list_files = list(files_dir.glob('*_files.yaml'))
    stats['total'] = len(file_list_files)
    
    # Load record IDs (using rglob to handle subdirectories)
    record_ids = set()
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        record_data = load_yaml_file(record_file)
        if 'id' in record_data:
            record_ids.add(record_data['id'])
    
    for file_list_file in file_list_files:
        try:
            file_list = load_yaml_file(file_list_file)
            
            # Check required fields
            if 'record_id' not in file_list:
                errors.append(f"{file_list_file.name}: Missing required field 'record_id'")
                continue
            
            record_id = file_list['record_id']
            if record_id not in record_ids:
                warnings.append(f"{file_list_file.name}: Referenced record {record_id} not found")
                stats['missing_records'] += 1
            
            # Check file count consistency
            if 'total_count' in file_list and 'files' in file_list:
                expected_count = file_list['total_count']
                actual_count = len(file_list['files'])
                if expected_count != actual_count and actual_count < expected_count:
                    warnings.append(f"{file_list_file.name}: File count mismatch (expected {expected_count}, found {actual_count})")
            
            stats['valid'] += 1
            
        except Exception as e:
            errors.append(f"{file_list_file.name}: Error loading - {e}")
    
    return {
        'errors': errors,
        'warnings': warnings,
        'stats': stats,
    }


def main():
    """Main validation function."""
    # Find project root by going up from dev/scripts/validate_yaml.py
    project_root = Path(__file__).resolve().parent.parent
    data_dir = project_root / 'data'
    
    collections_dir = data_dir / 'collections'
    records_dir = data_dir / 'records'
    files_dir = data_dir / 'files'
    metadata_dir = data_dir / 'metadata'
    
    print("=" * 60)
    print("YAML Database Validation")
    print("=" * 60)
    
    all_errors = []
    all_warnings = []
    
    # Validate collections
    print("\n[1/3] Validating collections...")
    if collections_dir.exists():
        result = validate_collections(collections_dir, records_dir)
        all_errors.extend(result['errors'])
        all_warnings.extend(result['warnings'])
        print(f"  Total: {result['stats']['total']}")
        print(f"  Valid: {result['stats']['valid']}")
        if result['errors']:
            print(f"  Errors: {len(result['errors'])}")
        if result['warnings']:
            print(f"  Warnings: {len(result['warnings'])}")
    else:
        print("  Collections directory not found")
    
    # Validate records
    print("\n[2/3] Validating records...")
    if records_dir.exists():
        result = validate_records(records_dir, collections_dir, metadata_dir)
        all_errors.extend(result['errors'])
        all_warnings.extend(result['warnings'])
        print(f"  Total: {result['stats']['total']}")
        print(f"  Valid: {result['stats']['valid']}")
        if result['errors']:
            print(f"  Errors: {len(result['errors'])}")
        if result['warnings']:
            print(f"  Warnings: {len(result['warnings'])}")
    else:
        print("  Records directory not found")
    
    # Validate file lists
    print("\n[3/3] Validating file lists...")
    if files_dir.exists():
        result = validate_file_lists(files_dir, records_dir)
        all_errors.extend(result['errors'])
        all_warnings.extend(result['warnings'])
        print(f"  Total: {result['stats']['total']}")
        print(f"  Valid: {result['stats']['valid']}")
        if result['errors']:
            print(f"  Errors: {len(result['errors'])}")
        if result['warnings']:
            print(f"  Warnings: {len(result['warnings'])}")
    else:
        print("  Files directory not found")
    
    # Summary
    print("\n" + "=" * 60)
    print("Validation Summary")
    print("=" * 60)
    print(f"Total Errors: {len(all_errors)}")
    print(f"Total Warnings: {len(all_warnings)}")
    
    if all_errors:
        print("\nErrors:")
        for error in all_errors[:10]:  # Show first 10
            print(f"  - {error}")
        if len(all_errors) > 10:
            print(f"  ... and {len(all_errors) - 10} more")
    
    if all_warnings:
        print("\nWarnings (first 10):")
        for warning in all_warnings[:10]:
            print(f"  - {warning}")
        if len(all_warnings) > 10:
            print(f"  ... and {len(all_warnings) - 10} more")
    
    if not all_errors:
        print("\n✓ Validation passed! (warnings are non-critical)")
        return 0
    else:
        print("\n✗ Validation failed!")
        return 1


if __name__ == '__main__':
    sys.exit(main())

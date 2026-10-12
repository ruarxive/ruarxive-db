#!/usr/bin/env python3
"""
Generate YAML files from normalized and matched data.
"""

import json
import yaml
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime


def sanitize_slug(text: str) -> str:
    """Create a filesystem-safe slug from text."""
    if not text:
        return 'unknown'
    # Replace spaces and special chars
    slug = text.lower().strip()
    slug = slug.replace(' ', '_')
    slug = slug.replace('/', '_')
    slug = slug.replace('\\', '_')
    # Remove special characters
    slug = ''.join(c for c in slug if c.isalnum() or c in ['_', '-'])
    # Limit length
    if len(slug) > 100:
        slug = slug[:100]
    return slug


def generate_collection_yaml(collection: Dict, records: Dict[str, Dict], output_dir: Path) -> None:
    """Generate YAML file for a collection."""
    collection_id = collection.get('id')
    slug = collection.get('slug') or sanitize_slug(collection.get('name', ''))
    
    # Build collection data
    collection_data = {
        'id': collection_id,
        'slug': slug,
        'name': collection.get('name', ''),
    }
    
    # Add optional fields
    if 'created' in collection:
        collection_data['created'] = collection['created']
    
    if 'description' in collection:
        collection_data['description'] = collection['description']
    
    if 'collection_type' in collection:
        collection_data['collection_type'] = collection['collection_type']
    
    if 'collection_date' in collection:
        collection_data['collection_date'] = collection['collection_date']
    
    if 'reason' in collection:
        collection_data['reason'] = collection['reason']
    
    if 'reason_url' in collection:
        collection_data['reason_url'] = collection['reason_url']
    
    # Add records summary
    plan_ids = collection.get('plan_ids', [])
    collection_records = []
    total_files = 0
    total_size = 0
    all_dirs = set()
    
    for plan_id in plan_ids:
        record = records.get(plan_id)
        if record:
            record_summary = {
                'id': record['id'],
                'name': record.get('name', ''),
                'url': record.get('url', ''),
                'status': record.get('status', ''),
            }
            collection_records.append(record_summary)
            
            # Aggregate file stats
            if 'files' in record:
                files_info = record['files']
                total_files += files_info.get('total_count', 0)
                total_size += files_info.get('total_size', 0)
                all_dirs.update(files_info.get('source_directories', []))
    
    collection_data['num_records'] = len(collection_records)
    collection_data['records'] = collection_records
    
    # Add file statistics
    if total_files > 0:
        collection_data['files'] = {
            'total_count': total_files,
            'total_size': total_size,
            'directories': sorted(list(all_dirs)),
        }
    
    # Write YAML file
    output_file = output_dir / f"{slug}.yaml"
    with open(output_file, 'w', encoding='utf-8') as f:
        yaml.dump(collection_data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    
    return output_file


def generate_record_yaml(record: Dict, output_dir: Path) -> None:
    """Generate YAML file for a record."""
    record_id = record.get('id')
    
    # Build record data
    record_data = {
        'id': record_id,
        'name': record.get('name', ''),
    }
    
    # Add URL and domain
    if 'url' in record:
        record_data['url'] = record['url']
    
    if 'domain' in record:
        record_data['domain'] = record['domain']
    
    # Add timestamps
    if 'created' in record:
        record_data['created'] = record['created']
    
    if 'date' in record:
        record_data['date'] = record['date']
    
    # Add status
    if 'status' in record:
        record_data['status'] = record['status']
    
    if 'status_id' in record:
        record_data['status_id'] = record['status_id']
    
    # Add resource type
    if 'resource_type' in record:
        record_data['resource_type'] = record['resource_type']
    
    if 'resource_type_id' in record:
        record_data['resource_type_id'] = record['resource_type_id']
    
    # Add reason
    if 'reason' in record:
        record_data['reason'] = record['reason']
    
    if 'reason_id' in record:
        record_data['reason_id'] = record['reason_id']
    
    if 'reason_url' in record:
        record_data['reason_url'] = record['reason_url']
    
    # Add strategy and tools
    if 'strategy' in record:
        record_data['strategy'] = record['strategy']
    
    if 'tools' in record:
        record_data['tools'] = record['tools']
    
    # Add format
    if 'format' in record:
        record_data['format'] = record['format']
    
    if 'format_id' in record:
        record_data['format_id'] = record['format_id']
    
    # Add collection reference
    if 'collection' in record:
        record_data['collection'] = record['collection']
    
    # Add source
    if 'source' in record:
        record_data['source'] = record['source']
    
    # Add priority
    if 'priority' in record:
        record_data['priority'] = record['priority']
    
    # Add storage URLs
    if 'storage_url' in record:
        record_data['storage_url'] = record['storage_url']
    
    if 'cloud_url' in record:
        record_data['cloud_url'] = record['cloud_url']
    
    # Add files information
    if 'files' in record:
        files_info = record['files'].copy()
        # Don't include full file list in main record, just reference
        if 'file_list' in files_info:
            record_data['files'] = {
                'total_count': files_info.get('total_count', 0),
                'total_size': files_info.get('total_size', 0),
                'source_directories': files_info.get('source_directories', []),
                'file_list': files_info['file_list'],
            }
    
    # Write YAML file
    output_file = output_dir / f"{record_id}.yaml"
    with open(output_file, 'w', encoding='utf-8') as f:
        yaml.dump(record_data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    
    return output_file


def generate_file_list_yaml(record_id: str, record_name: str, files: List[Dict], output_dir: Path) -> None:
    """Generate YAML file for a record's file list."""
    file_list_data = {
        'record_id': record_id,
        'record_name': record_name,
        'total_count': len(files),
        'total_size': sum(f.get('size', 0) or 0 for f in files),
    }
    
    # Add source directories
    source_dirs = set(f.get('source_directory', '') for f in files if f.get('source_directory'))
    if source_dirs:
        file_list_data['source_directories'] = sorted(list(source_dirs))
    
    # Add files (limit to reasonable number for readability)
    file_list_data['files'] = files[:5000]  # Limit to 5000 files per list
    
    # Write YAML file
    output_file = output_dir / f"{record_id}_files.yaml"
    with open(output_file, 'w', encoding='utf-8') as f:
        yaml.dump(file_list_data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    
    return output_file


def generate_metadata_yaml(lookups: Dict[str, Dict], output_dir: Path) -> None:
    """Generate YAML files for metadata lookup tables."""
    output_dir.mkdir(exist_ok=True)
    
    # Map lookup names to file names (skip collection as it's not metadata)
    file_name_map = {
        'status': 'status.yaml',
        'source': 'sources.yaml',
        'resource_type': 'resource_types.yaml',
        'format': 'formats.yaml',
        'reason': 'reasons.yaml',
    }
    
    for lookup_name, lookup_data in lookups.items():
        # Skip collection lookup (collections are in collections/ directory)
        if lookup_name == 'collection':
            continue
        
        # Skip if not in file name map
        if lookup_name not in file_name_map:
            continue
        
        items = []
        for item_id, item_data in lookup_data.items():
            item = {
                'id': item_id,
                'name': item_data.get('name', ''),
            }
            if 'created' in item_data:
                item['created'] = item_data['created']
            items.append(item)
        
        # Sort by name
        items.sort(key=lambda x: x.get('name', ''))
        
        metadata = {'items': items}
        
        file_name = file_name_map[lookup_name]
        output_file = output_dir / file_name
        
        with open(output_file, 'w', encoding='utf-8') as f:
            yaml.dump(metadata, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        
        print(f"  Generated {file_name} with {len(items)} items")
        
        file_name = file_name_map.get(lookup_name, f"{lookup_name}.yaml")
        output_file = output_dir / file_name
        
        with open(output_file, 'w', encoding='utf-8') as f:
            yaml.dump(metadata, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        
        print(f"  Generated {file_name} with {len(items)} items")


def main():
    """Main YAML generation function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    normalized_dir = project_root / 'data' / 'normalized'
    output_base = project_root / 'data'
    
    collections_dir = output_base / 'collections'
    records_dir = output_base / 'records'
    files_dir = output_base / 'files'
    metadata_dir = output_base / 'metadata'
    
    # Create output directories
    collections_dir.mkdir(exist_ok=True)
    records_dir.mkdir(exist_ok=True)
    files_dir.mkdir(exist_ok=True)
    metadata_dir.mkdir(exist_ok=True)
    
    print("Loading normalized data...")
    
    # Load collections
    with open(normalized_dir / 'collections.json', 'r', encoding='utf-8') as f:
        collections = json.load(f)
    
    # Load records
    records_file = normalized_dir / 'plans_with_files.json'
    if not records_file.exists():
        records_file = normalized_dir / 'plans.json'
    
    with open(records_file, 'r', encoding='utf-8') as f:
        records = json.load(f)
    
    # Create records dict
    records_dict = {r['id']: r for r in records}
    
    # Load lookups
    with open(normalized_dir / 'lookups.json', 'r', encoding='utf-8') as f:
        lookups = json.load(f)
    
    print(f"Generating YAML files...")
    print(f"  Collections: {len(collections)}")
    print(f"  Records: {len(records_dict)}")
    
    # Generate collection YAML files
    print("\nGenerating collection YAML files...")
    for collection in collections:
        generate_collection_yaml(collection, records_dict, collections_dir)
    print(f"  ✓ Generated {len(collections)} collection files")
    
    # Generate record YAML files
    print("\nGenerating record YAML files...")
    for record in records:
        generate_record_yaml(record, records_dir)
    print(f"  ✓ Generated {len(records)} record files")
    
    # Generate file list YAML files
    print("\nGenerating file list YAML files...")
    file_count = 0
    for record in records:
        if 'files' in record and 'file_list' in record['files']:
            record_id = record['id']
            record_name = record.get('name', '')
            
            # Load file list from JSON
            file_list_json = files_dir / f"{record_id}_files.json"
            if file_list_json.exists():
                with open(file_list_json, 'r', encoding='utf-8') as f:
                    file_data = json.load(f)
                    files_list = file_data.get('files', [])
                    if files_list:
                        generate_file_list_yaml(record_id, record_name, files_list, files_dir)
                        file_count += 1
    print(f"  ✓ Generated {file_count} file list files")
    
    # Generate metadata YAML files
    print("\nGenerating metadata YAML files...")
    generate_metadata_yaml(lookups, metadata_dir)
    
    print("\n✓ YAML generation complete!")
    print(f"  Collections: {collections_dir}")
    print(f"  Records: {records_dir}")
    print(f"  Files: {files_dir}")
    print(f"  Metadata: {metadata_dir}")


if __name__ == '__main__':
    main()

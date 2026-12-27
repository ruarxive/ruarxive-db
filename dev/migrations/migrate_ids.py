#!/usr/bin/env python3
"""
Migrate Airtable IDs to slug-based IDs throughout the YAML database.
"""

import yaml
import json
import re
import shutil
from pathlib import Path
from typing import Dict, List, Set, Any
from collections import defaultdict
from urllib.parse import urlparse


def generate_slug(text: str, prefix: str = "") -> str:
    """Generate slug from text with optional prefix."""
    if not text:
        return "unknown"
    
    # Convert to lowercase
    slug = text.lower().strip()
    
    # Handle Cyrillic and special characters - transliterate common patterns
    # For now, just remove special chars and replace spaces
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[-\s]+', '-', slug)
    slug = slug.strip('-')
    
    # Limit length
    if len(slug) > 100:
        slug = slug[:100]
    
    # Add prefix if provided
    if prefix:
        slug = f"{prefix}-{slug}"
    
    return slug or "unknown"


def extract_domain_slug(url: str) -> str:
    """Extract domain from URL and convert to slug."""
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        domain = parsed.netloc or parsed.path.split('/')[0]
        # Remove www. prefix
        if domain.startswith('www.'):
            domain = domain[4:]
        # Remove port if present
        domain = domain.split(':')[0]
        # Replace dots with hyphens
        return domain.replace('.', '-').lower()
    except Exception:
        return ""


def load_yaml_file(file_path: Path) -> Dict:
    """Load YAML file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def save_yaml_file(file_path: Path, data: Dict) -> None:
    """Save YAML file."""
    with open(file_path, 'w', encoding='utf-8') as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)


def build_id_mappings(project_root: Path) -> Dict[str, Dict[str, str]]:
    """Build ID mappings for all entity types."""
    mappings = {
        'status': {},
        'sources': {},
        'resource_types': {},
        'formats': {},
        'reasons': {},
        'collections': {},
        'records': {},
    }
    
    # Track used slugs to handle collisions
    used_slugs: Dict[str, Set[str]] = defaultdict(set)
    
    # Process metadata files
    metadata_dir = project_root / 'data' / 'metadata'
    
    for metadata_file in metadata_dir.glob('*.yaml'):
        metadata_data = load_yaml_file(metadata_file)
        if 'items' not in metadata_data:
            continue
        
        # Determine entity type from filename
        if metadata_file.name == 'status.yaml':
            entity_type = 'status'
            prefix = 'status'
        elif metadata_file.name == 'sources.yaml':
            entity_type = 'sources'
            prefix = 'source'
        elif metadata_file.name == 'resource_types.yaml':
            entity_type = 'resource_types'
            prefix = 'resource-type'
        elif metadata_file.name == 'formats.yaml':
            entity_type = 'formats'
            prefix = 'format'
        elif metadata_file.name == 'reasons.yaml':
            entity_type = 'reasons'
            prefix = 'reason'
        else:
            continue
        
        for item in metadata_data['items']:
            old_id = item.get('id')
            name = item.get('name', '')
            
            if not old_id:
                continue
            
            # Generate slug from name
            slug = generate_slug(name, prefix)
            
            # Handle collisions
            original_slug = slug
            counter = 1
            while slug in used_slugs[entity_type]:
                slug = f"{original_slug}-{counter}"
                counter += 1
            
            used_slugs[entity_type].add(slug)
            mappings[entity_type][old_id] = slug
    
    # Process collections
    collections_dir = project_root / 'data' / 'collections'
    for collection_file in collections_dir.glob('*.yaml'):
        collection_data = load_yaml_file(collection_file)
        old_id = collection_data.get('id')
        slug = collection_data.get('slug', '')
        
        if old_id and slug:
            mappings['collections'][old_id] = slug
    
    # Process records (using rglob to handle subdirectories)
    records_dir = project_root / 'data' / 'records'
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        old_id = record_data.get('id')
        name = record_data.get('name', '')
        url = record_data.get('url', '')
        
        if not old_id:
            continue
        
        # Prefer URL domain for slug, fallback to name
        if url:
            domain_slug = extract_domain_slug(url)
            if domain_slug:
                slug = f"record-{domain_slug}"
            else:
                slug = generate_slug(name, 'record')
        else:
            slug = generate_slug(name, 'record')
        
        # Handle collisions
        original_slug = slug
        counter = 1
        while slug in used_slugs['records']:
            slug = f"{original_slug}-{counter}"
            counter += 1
        
        used_slugs['records'].add(slug)
        mappings['records'][old_id] = slug
    
    return mappings


def update_metadata_files(project_root: Path, mappings: Dict[str, Dict[str, str]]) -> None:
    """Update metadata YAML files with new IDs."""
    metadata_dir = project_root / 'data' / 'metadata'
    
    file_mappings = {
        'status.yaml': ('status', mappings['status']),
        'sources.yaml': ('sources', mappings['sources']),
        'resource_types.yaml': ('resource_types', mappings['resource_types']),
        'formats.yaml': ('formats', mappings['formats']),
        'reasons.yaml': ('reasons', mappings['reasons']),
    }
    
    for filename, (entity_type, id_map) in file_mappings.items():
        file_path = metadata_dir / filename
        if not file_path.exists():
            continue
        
        metadata_data = load_yaml_file(file_path)
        if 'items' not in metadata_data:
            continue
        
        # Update IDs in items
        for item in metadata_data['items']:
            old_id = item.get('id')
            if old_id and old_id in id_map:
                item['id'] = id_map[old_id]
        
        save_yaml_file(file_path, metadata_data)
        print(f"  Updated {filename}")


def update_collection_files(project_root: Path, mappings: Dict[str, Dict[str, str]]) -> None:
    """Update collection YAML files with new IDs."""
    collections_dir = project_root / 'data' / 'collections'
    collections_map = mappings['collections']
    records_map = mappings['records']
    
    for collection_file in collections_dir.glob('*.yaml'):
        collection_data = load_yaml_file(collection_file)
        
        # Update collection ID
        old_id = collection_data.get('id')
        if old_id and old_id in collections_map:
            collection_data['id'] = collections_map[old_id]
        
        # Update record IDs in records list
        if 'records' in collection_data:
            for record in collection_data['records']:
                old_record_id = record.get('id')
                if old_record_id and old_record_id in records_map:
                    record['id'] = records_map[old_record_id]
        
        save_yaml_file(collection_file, collection_data)
    
    print(f"  Updated {len(list(collections_dir.glob('*.yaml')))} collection files")


def update_record_files(project_root: Path, mappings: Dict[str, Dict[str, str]]) -> Dict[str, str]:
    """Update record YAML files with new IDs and return old->new filename mapping."""
    records_dir = project_root / 'data' / 'records'
    records_map = mappings['records']
    status_map = mappings['status']
    resource_types_map = mappings['resource_types']
    reasons_map = mappings['reasons']
    formats_map = mappings['formats']
    collections_map = mappings['collections']
    sources_map = mappings['sources']
    
    filename_mapping = {}  # old_filename -> new_filename
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        
        # Update record ID
        old_id = record_data.get('id')
        if old_id and old_id in records_map:
            new_id = records_map[old_id]
            record_data['id'] = new_id
            filename_mapping[record_file.name] = f"{new_id}.yaml"
        
        # Update status_id
        if 'status_id' in record_data:
            old_status_id = record_data['status_id']
            if old_status_id in status_map:
                record_data['status_id'] = status_map[old_status_id]
        
        # Update resource_type_id
        if 'resource_type_id' in record_data:
            old_rt_id = record_data['resource_type_id']
            if old_rt_id in resource_types_map:
                record_data['resource_type_id'] = resource_types_map[old_rt_id]
        
        # Update reason_id
        if 'reason_id' in record_data:
            old_reason_id = record_data['reason_id']
            if old_reason_id in reasons_map:
                record_data['reason_id'] = reasons_map[old_reason_id]
        
        # Update format_id
        if 'format_id' in record_data:
            old_format_id = record_data['format_id']
            if old_format_id in formats_map:
                record_data['format_id'] = formats_map[old_format_id]
        
        # Update collection.id
        if 'collection' in record_data and isinstance(record_data['collection'], dict):
            old_coll_id = record_data['collection'].get('id')
            if old_coll_id and old_coll_id in collections_map:
                record_data['collection']['id'] = collections_map[old_coll_id]
        
        # Update source.id
        if 'source' in record_data and isinstance(record_data['source'], dict):
            old_source_id = record_data['source'].get('id')
            if old_source_id and old_source_id in sources_map:
                record_data['source']['id'] = sources_map[old_source_id]
        
        # Save with new filename
        if record_file.name in filename_mapping:
            new_filename = filename_mapping[record_file.name]
            new_file_path = records_dir / new_filename
            save_yaml_file(new_file_path, record_data)
            # Remove old file if name changed
            if record_file.name != new_filename:
                record_file.unlink()
        else:
            save_yaml_file(record_file, record_data)
    
    print(f"  Updated {len(filename_mapping)} record files")
    return filename_mapping


def update_file_lists(project_root: Path, mappings: Dict[str, Dict[str, str]], filename_mapping: Dict[str, str]) -> None:
    """Update file list YAML files with new record IDs."""
    files_dir = project_root / 'data' / 'files'
    records_map = mappings['records']
    
    if not files_dir.exists():
        return
    
    updated_count = 0
    for file_list_file in files_dir.glob('*_files.yaml'):
        file_list_data = load_yaml_file(file_list_file)
        
        # Update record_id
        old_record_id = file_list_data.get('record_id')
        if old_record_id and old_record_id in records_map:
            new_record_id = records_map[old_record_id]
            file_list_data['record_id'] = new_record_id
            
            # Rename file if needed
            old_filename = file_list_file.name
            # Extract old record ID from filename (format: recXXX_files.yaml)
            old_id_from_filename = old_filename.replace('_files.yaml', '')
            if old_id_from_filename in records_map:
                new_filename = f"{records_map[old_id_from_filename]}_files.yaml"
                new_file_path = files_dir / new_filename
                save_yaml_file(new_file_path, file_list_data)
                if old_filename != new_filename:
                    file_list_file.unlink()
                updated_count += 1
            else:
                save_yaml_file(file_list_file, file_list_data)
                updated_count += 1
    
    if updated_count > 0:
        print(f"  Updated {updated_count} file list files")


def main():
    """Main migration function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    print("=" * 60)
    print("ID Migration: Airtable IDs -> Slug-based IDs")
    print("=" * 60)
    
    # Create backup
    print("\n[Step 1] Creating backup...")
    backup_dir = project_root / 'data' / 'backup_before_id_migration'
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    
    data_dir = project_root / 'data'
    for subdir in ['collections', 'records', 'files', 'metadata']:
        source_dir = data_dir / subdir
        if source_dir.exists():
            backup_subdir = backup_dir / subdir
            backup_subdir.mkdir(parents=True, exist_ok=True)
            for yaml_file in source_dir.glob('*.yaml'):
                shutil.copy2(yaml_file, backup_subdir / yaml_file.name)
    
    print(f"  Backup created at {backup_dir}")
    
    # Build ID mappings
    print("\n[Step 2] Building ID mappings...")
    mappings = build_id_mappings(project_root)
    
    total_mappings = sum(len(m) for m in mappings.values())
    print(f"  Generated {total_mappings} ID mappings:")
    for entity_type, id_map in mappings.items():
        print(f"    {entity_type}: {len(id_map)} items")
    
    # Save mapping file
    mapping_file = project_root / 'data' / 'id_mapping.json'
    with open(mapping_file, 'w', encoding='utf-8') as f:
        json.dump(mappings, f, ensure_ascii=False, indent=2)
    print(f"  Saved mapping to {mapping_file}")
    
    # Update metadata files
    print("\n[Step 3] Updating metadata files...")
    update_metadata_files(project_root, mappings)
    
    # Update collection files
    print("\n[Step 4] Updating collection files...")
    update_collection_files(project_root, mappings)
    
    # Update record files
    print("\n[Step 5] Updating record files...")
    filename_mapping = update_record_files(project_root, mappings)
    
    # Update file lists
    print("\n[Step 6] Updating file list files...")
    update_file_lists(project_root, mappings, filename_mapping)
    
    print("\n" + "=" * 60)
    print("✓ Migration complete!")
    print("=" * 60)
    print(f"  Backup: {backup_dir}")
    print(f"  Mapping: {mapping_file}")
    print("\nNext steps:")
    print("  1. Run validation: python3 scripts/validate_yaml.py")
    print("  2. Review changes and test")
    print("  3. If issues, restore from backup")


if __name__ == '__main__':
    main()

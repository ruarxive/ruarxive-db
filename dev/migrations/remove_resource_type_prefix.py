#!/usr/bin/env python3
"""
Remove "resource-type-" prefix from resource type IDs and update all references.
"""

import yaml
import json
import shutil
from pathlib import Path
from typing import Dict


def load_yaml_file(file_path: Path) -> Dict:
    """Load YAML file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def save_yaml_file(file_path: Path, data: Dict) -> None:
    """Save YAML file."""
    with open(file_path, 'w', encoding='utf-8') as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)


def remove_resource_type_prefix(old_id: str) -> str:
    """Remove 'resource-type-' prefix from ID."""
    if old_id.startswith('resource-type-'):
        return old_id[14:]  # Remove 'resource-type-' prefix (14 characters)
    return old_id


def build_resource_type_id_mapping(project_root: Path) -> Dict[str, str]:
    """Build mapping from old resource type IDs to new IDs (without prefix)."""
    resource_types_file = project_root / 'data' / 'metadata' / 'resource_types.yaml'
    
    if not resource_types_file.exists():
        print(f"Error: {resource_types_file} not found")
        return {}
    
    resource_types_data = load_yaml_file(resource_types_file)
    mapping = {}
    
    if 'items' in resource_types_data:
        for item in resource_types_data['items']:
            old_id = item.get('id')
            if old_id:
                new_id = remove_resource_type_prefix(old_id)
                mapping[old_id] = new_id
                item['id'] = new_id
    
    return mapping


def update_resource_types_file(project_root: Path, mapping: Dict[str, str]) -> None:
    """Update resource_types.yaml file with new IDs."""
    resource_types_file = project_root / 'data' / 'metadata' / 'resource_types.yaml'
    resource_types_data = load_yaml_file(resource_types_file)
    
    if 'items' in resource_types_data:
        for item in resource_types_data['items']:
            old_id = item.get('id')
            if old_id and old_id in mapping:
                item['id'] = mapping[old_id]
    
    save_yaml_file(resource_types_file, resource_types_data)
    print(f"  Updated {resource_types_file}")


def update_record_files(project_root: Path, mapping: Dict[str, str]) -> int:
    """Update record YAML files with new resource type IDs."""
    records_dir = project_root / 'data' / 'records'
    updated_count = 0
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        updated = False
        
        # Update resource_type_id field
        old_resource_type_id = record_data.get('resource_type_id')
        if old_resource_type_id and old_resource_type_id in mapping:
            record_data['resource_type_id'] = mapping[old_resource_type_id]
            updated = True
        
        if updated:
            save_yaml_file(record_file, record_data)
            updated_count += 1
    
    return updated_count


def main():
    """Main function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    print("=" * 60)
    print("Remove 'resource-type-' Prefix from Resource Type IDs")
    print("=" * 60)
    
    # Create backup
    print("\n[Step 1] Creating backup...")
    backup_dir = project_root / 'data' / 'backup_before_resource_type_prefix_removal'
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    
    # Backup resource_types.yaml
    resource_types_file = project_root / 'data' / 'metadata' / 'resource_types.yaml'
    if resource_types_file.exists():
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(resource_types_file, backup_dir / 'resource_types.yaml')
    
    # Backup records directory
    records_dir = project_root / 'data' / 'records'
    if records_dir.exists():
        backup_records_dir = backup_dir / 'records'
        backup_records_dir.mkdir(parents=True, exist_ok=True)
        for yaml_file in records_dir.rglob('*.yaml'):
            if not yaml_file.name.endswith('_files.yaml'):
                # Preserve subdirectory structure in backup
                rel_path = yaml_file.relative_to(records_dir)
                backup_file = backup_records_dir / rel_path
                backup_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(yaml_file, backup_file)
    
    print(f"  Backup created at {backup_dir}")
    
    # Build ID mapping
    print("\n[Step 2] Building resource type ID mapping...")
    mapping = build_resource_type_id_mapping(project_root)
    print(f"  Generated {len(mapping)} ID mappings")
    for old_id, new_id in mapping.items():
        print(f"    {old_id} -> {new_id}")
    
    if not mapping:
        print("  Error: No mappings found. Exiting.")
        return
    
    # Save mapping file
    mapping_file = project_root / 'data' / 'resource_type_id_prefix_removal_mapping.json'
    with open(mapping_file, 'w', encoding='utf-8') as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)
    print(f"  Saved mapping to {mapping_file}")
    
    # Update resource_types file
    print("\n[Step 3] Updating resource_types.yaml...")
    update_resource_types_file(project_root, mapping)
    
    # Update record files
    print("\n[Step 4] Updating record files...")
    updated_count = update_record_files(project_root, mapping)
    print(f"  Updated {updated_count} record files")
    
    print("\n" + "=" * 60)
    print("✓ Prefix removal complete!")
    print("=" * 60)
    print(f"  Backup: {backup_dir}")
    print(f"  Mapping: {mapping_file}")
    print("\nNext steps:")
    print("  1. Run validation: python3 scripts/validate_yaml.py")
    print("  2. Review changes and test")
    print("  3. If issues, restore from backup")


if __name__ == '__main__':
    main()

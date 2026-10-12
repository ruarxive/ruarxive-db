#!/usr/bin/env python3
"""
Remove "record-" prefix from all record IDs and update all references.
"""

import yaml
import json
import shutil
from pathlib import Path
from typing import Dict, Set
from collections import defaultdict


def load_yaml_file(file_path: Path) -> Dict:
    """Load YAML file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def save_yaml_file(file_path: Path, data: Dict) -> None:
    """Save YAML file."""
    with open(file_path, 'w', encoding='utf-8') as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)


def remove_record_prefix(old_id: str) -> str:
    """Remove 'record-' prefix from ID."""
    if old_id.startswith('record-'):
        return old_id[7:]  # Remove 'record-' prefix (7 characters)
    return old_id


def build_record_id_mapping(project_root: Path) -> Dict[str, str]:
    """Build mapping from old record IDs to new IDs (without prefix)."""
    records_dir = project_root / 'data' / 'records'
    mapping = {}
    used_ids: Set[str] = set()
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        old_id = record_data.get('id')
        
        if not old_id:
            continue
        
        # Remove prefix
        new_id = remove_record_prefix(old_id)
        
        # Handle collisions
        original_new_id = new_id
        counter = 1
        while new_id in used_ids:
            new_id = f"{original_new_id}-{counter}"
            counter += 1
        
        used_ids.add(new_id)
        mapping[old_id] = new_id
    
    return mapping


def update_record_files(project_root: Path, mapping: Dict[str, str]) -> Dict[str, str]:
    """Update record YAML files and rename them. Returns filename mapping."""
    records_dir = project_root / 'data' / 'records'
    filename_mapping = {}  # old_filename -> new_filename
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        old_id = record_data.get('id')
        
        if not old_id or old_id not in mapping:
            continue
        
        new_id = mapping[old_id]
        record_data['id'] = new_id
        
        # Determine new filename
        old_filename = record_file.name
        new_filename = f"{new_id}.yaml"
        filename_mapping[old_filename] = new_filename
        
        # Save with new filename
        new_file_path = records_dir / new_filename
        save_yaml_file(new_file_path, record_data)
        
        # Remove old file if name changed
        if old_filename != new_filename:
            record_file.unlink()
    
    return filename_mapping


def update_collection_files(project_root: Path, mapping: Dict[str, str]) -> None:
    """Update collection YAML files with new record IDs."""
    collections_dir = project_root / 'data' / 'collections'
    
    for collection_file in collections_dir.glob('*.yaml'):
        collection_data = load_yaml_file(collection_file)
        updated = False
        
        # Update record IDs in records list
        if 'records' in collection_data:
            for record in collection_data['records']:
                old_record_id = record.get('id')
                if old_record_id and old_record_id in mapping:
                    record['id'] = mapping[old_record_id]
                    updated = True
        
        if updated:
            save_yaml_file(collection_file, collection_data)
    
    print(f"  Updated {len(list(collections_dir.glob('*.yaml')))} collection files")


def update_file_lists(project_root: Path, mapping: Dict[str, str]) -> None:
    """Update file list YAML files with new record IDs."""
    files_dir = project_root / 'data' / 'files'
    
    if not files_dir.exists():
        return
    
    updated_count = 0
    for file_list_file in files_dir.glob('*_files.yaml'):
        file_list_data = load_yaml_file(file_list_file)
        
        # Update record_id
        old_record_id = file_list_data.get('record_id')
        if old_record_id and old_record_id in mapping:
            new_record_id = mapping[old_record_id]
            file_list_data['record_id'] = new_record_id
            
            # Rename file if needed
            old_filename = file_list_file.name
            # Extract old record ID from filename (format: record-XXX_files.yaml)
            old_id_from_filename = old_filename.replace('_files.yaml', '')
            if old_id_from_filename in mapping:
                new_filename = f"{mapping[old_id_from_filename]}_files.yaml"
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
    """Main function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    print("=" * 60)
    print("Remove 'record-' Prefix from Record IDs")
    print("=" * 60)
    
    # Create backup
    print("\n[Step 1] Creating backup...")
    backup_dir = project_root / 'data' / 'backup_before_prefix_removal'
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    
    data_dir = project_root / 'data'
    for subdir in ['collections', 'records', 'files']:
        source_dir = data_dir / subdir
        if source_dir.exists():
            backup_subdir = backup_dir / subdir
            backup_subdir.mkdir(parents=True, exist_ok=True)
            for yaml_file in source_dir.glob('*.yaml'):
                shutil.copy2(yaml_file, backup_subdir / yaml_file.name)
    
    print(f"  Backup created at {backup_dir}")
    
    # Build ID mapping
    print("\n[Step 2] Building record ID mapping...")
    mapping = build_record_id_mapping(project_root)
    print(f"  Generated {len(mapping)} ID mappings")
    
    # Check for potential collisions
    new_ids = list(mapping.values())
    from collections import Counter
    collisions = {k: v for k, v in Counter(new_ids).items() if v > 1}
    if collisions:
        print(f"  Warning: {len(collisions)} potential ID collisions detected")
        for new_id, count in list(collisions.items())[:5]:
            print(f"    {new_id}: {count} records")
    else:
        print("  ✓ All IDs are unique")
    
    # Save mapping file
    mapping_file = project_root / 'data' / 'record_id_prefix_removal_mapping.json'
    with open(mapping_file, 'w', encoding='utf-8') as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)
    print(f"  Saved mapping to {mapping_file}")
    
    # Update record files
    print("\n[Step 3] Updating record files...")
    filename_mapping = update_record_files(project_root, mapping)
    print(f"  Updated {len(filename_mapping)} record files")
    if len(filename_mapping) != len(mapping):
        print(f"  Warning: {len(mapping) - len(filename_mapping)} files not updated")
    
    # Update collection files
    print("\n[Step 4] Updating collection files...")
    update_collection_files(project_root, mapping)
    
    # Update file lists
    print("\n[Step 5] Updating file list files...")
    update_file_lists(project_root, mapping)
    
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

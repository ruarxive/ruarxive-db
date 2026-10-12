#!/usr/bin/env python3
"""
Reorganize record files into collection-based subdirectories.
"""

import yaml
import json
import shutil
from pathlib import Path
from typing import Dict, List
from collections import defaultdict


def load_yaml_file(file_path: Path) -> Dict:
    """Load YAML file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def reorganize_records(project_root: Path) -> Dict[str, List[str]]:
    """
    Reorganize records into collection-based subdirectories.
    Returns mapping of collection_id -> list of moved file names.
    """
    records_dir = project_root / 'data' / 'records'
    
    # Group records by collection
    records_by_collection = defaultdict(list)
    records_without_collection = []
    
    print("Analyzing records...")
    for record_file in records_dir.glob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        collection = record_data.get('collection', {})
        collection_id = collection.get('id')
        
        if collection_id:
            records_by_collection[collection_id].append(record_file)
        else:
            records_without_collection.append(record_file)
    
    print(f"  Found {len(records_by_collection)} collections")
    print(f"  Found {sum(len(files) for files in records_by_collection.values())} records with collections")
    if records_without_collection:
        print(f"  Warning: {len(records_without_collection)} records without collections")
    
    # Create subdirectories and move files
    moved_files = {}
    
    for collection_id, record_files in records_by_collection.items():
        # Create subdirectory
        collection_dir = records_dir / collection_id
        collection_dir.mkdir(exist_ok=True)
        
        moved_files[collection_id] = []
        
        for record_file in record_files:
            # Move file to subdirectory
            new_path = collection_dir / record_file.name
            shutil.move(str(record_file), str(new_path))
            moved_files[collection_id].append(record_file.name)
            print(f"  Moved {record_file.name} -> {collection_id}/{record_file.name}")
    
    # Handle records without collections (shouldn't happen, but just in case)
    if records_without_collection:
        no_collection_dir = records_dir / '_no_collection'
        no_collection_dir.mkdir(exist_ok=True)
        moved_files['_no_collection'] = []
        
        for record_file in records_without_collection:
            new_path = no_collection_dir / record_file.name
            shutil.move(str(record_file), str(new_path))
            moved_files['_no_collection'].append(record_file.name)
            print(f"  Moved {record_file.name} -> _no_collection/{record_file.name}")
    
    return moved_files


def main():
    """Main function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    print("=" * 60)
    print("Reorganize Records by Collection")
    print("=" * 60)
    
    # Create backup
    print("\n[Step 1] Creating backup...")
    records_dir = project_root / 'data' / 'records'
    backup_dir = project_root / 'data' / 'backup_records_before_reorganization'
    
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    
    # Backup all record files (not directories)
    backup_dir.mkdir(parents=True, exist_ok=True)
    for record_file in records_dir.glob('*.yaml'):
        shutil.copy2(record_file, backup_dir / record_file.name)
    
    print(f"  Backup created at {backup_dir}")
    print(f"  Backed up {len(list(backup_dir.glob('*.yaml')))} files")
    
    # Reorganize
    print("\n[Step 2] Reorganizing records...")
    moved_files = reorganize_records(project_root)
    
    # Save mapping
    print("\n[Step 3] Saving reorganization mapping...")
    mapping_file = project_root / 'data' / 'records_reorganization_mapping.json'
    with open(mapping_file, 'w', encoding='utf-8') as f:
        json.dump(moved_files, f, ensure_ascii=False, indent=2)
    print(f"  Saved mapping to {mapping_file}")
    
    # Summary
    print("\n" + "=" * 60)
    print("✓ Reorganization complete!")
    print("=" * 60)
    total_moved = sum(len(files) for files in moved_files.values())
    print(f"  Moved {total_moved} records into {len(moved_files)} subdirectories")
    print(f"  Backup: {backup_dir}")
    print(f"  Mapping: {mapping_file}")
    print("\nNext steps:")
    print("  1. Update scripts to use rglob for subdirectories")
    print("  2. Run validation: python3 scripts/validate_yaml.py")
    print("  3. Review changes and test")
    print("  4. If issues, restore from backup")


if __name__ == '__main__':
    main()

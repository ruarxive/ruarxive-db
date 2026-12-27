#!/usr/bin/env python3
"""
Remove "source-" prefix from source IDs and update all references.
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


def remove_source_prefix(old_id: str) -> str:
    """Remove 'source-' prefix from ID."""
    if old_id.startswith('source-'):
        return old_id[7:]  # Remove 'source-' prefix (7 characters)
    return old_id


def build_source_id_mapping(project_root: Path) -> Dict[str, str]:
    """Build mapping from old source IDs to new IDs (without prefix)."""
    sources_file = project_root / 'data' / 'metadata' / 'sources.yaml'
    
    if not sources_file.exists():
        print(f"Error: {sources_file} not found")
        return {}
    
    sources_data = load_yaml_file(sources_file)
    mapping = {}
    
    if 'items' in sources_data:
        for item in sources_data['items']:
            old_id = item.get('id')
            if old_id:
                new_id = remove_source_prefix(old_id)
                mapping[old_id] = new_id
                item['id'] = new_id
    
    return mapping


def update_sources_file(project_root: Path, mapping: Dict[str, str]) -> None:
    """Update sources.yaml file with new IDs."""
    sources_file = project_root / 'data' / 'metadata' / 'sources.yaml'
    sources_data = load_yaml_file(sources_file)
    
    if 'items' in sources_data:
        for item in sources_data['items']:
            old_id = item.get('id')
            if old_id and old_id in mapping:
                item['id'] = mapping[old_id]
    
    save_yaml_file(sources_file, sources_data)
    print(f"  Updated {sources_file}")


def update_record_files(project_root: Path, mapping: Dict[str, str]) -> int:
    """Update record YAML files with new source IDs."""
    records_dir = project_root / 'data' / 'records'
    updated_count = 0
    
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        updated = False
        
        # Update source.id field (source is a nested object)
        if 'source' in record_data and isinstance(record_data['source'], dict):
            old_source_id = record_data['source'].get('id')
            if old_source_id and old_source_id in mapping:
                record_data['source']['id'] = mapping[old_source_id]
                updated = True
        
        if updated:
            save_yaml_file(record_file, record_data)
            updated_count += 1
    
    return updated_count


def main():
    """Main function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    print("=" * 60)
    print("Remove 'source-' Prefix from Source IDs")
    print("=" * 60)
    
    # Create backup
    print("\n[Step 1] Creating backup...")
    backup_dir = project_root / 'data' / 'backup_before_source_prefix_removal'
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    
    # Backup sources.yaml
    sources_file = project_root / 'data' / 'metadata' / 'sources.yaml'
    if sources_file.exists():
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sources_file, backup_dir / 'sources.yaml')
    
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
    print("\n[Step 2] Building source ID mapping...")
    mapping = build_source_id_mapping(project_root)
    print(f"  Generated {len(mapping)} ID mappings")
    for old_id, new_id in mapping.items():
        print(f"    {old_id} -> {new_id}")
    
    if not mapping:
        print("  Error: No mappings found. Exiting.")
        return
    
    # Save mapping file
    mapping_file = project_root / 'data' / 'source_id_prefix_removal_mapping.json'
    with open(mapping_file, 'w', encoding='utf-8') as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)
    print(f"  Saved mapping to {mapping_file}")
    
    # Update sources file
    print("\n[Step 3] Updating sources.yaml...")
    update_sources_file(project_root, mapping)
    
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

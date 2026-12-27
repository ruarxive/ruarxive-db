#!/usr/bin/env python3
"""
Transform record YAML files to move storage_url and cloud_url into resources array.
"""

import yaml
from pathlib import Path
from typing import Dict, List, Any, Optional
from urllib.parse import urlparse
import sys


def extract_filename_from_url(url: str) -> str:
    """Extract filename from URL path."""
    parsed = urlparse(url)
    path = parsed.path.rstrip('/')
    if path:
        return path.split('/')[-1]
    return ''


def transform_record(data: Dict[str, Any]) -> Dict[str, Any]:
    """Transform a record by moving storage_url and cloud_url to resources array."""
    resources: List[Dict[str, str]] = []
    
    # Process storage_url
    if 'storage_url' in data:
        storage_url = data['storage_url']
        filename = extract_filename_from_url(storage_url)
        resources.append({
            'type': 'storage',
            'name': filename,
            'url': storage_url
        })
        del data['storage_url']
    
    # Process cloud_url
    if 'cloud_url' in data:
        cloud_url = data['cloud_url']
        filename = extract_filename_from_url(cloud_url)
        resources.append({
            'type': 'cloud',
            'name': filename,
            'url': cloud_url
        })
        del data['cloud_url']
    
    # Add resources array if we have any resources
    if resources:
        data['resources'] = resources
    
    return data


def process_yaml_file(file_path: Path) -> bool:
    """Process a single YAML file."""
    try:
        # Load YAML
        with open(file_path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)
        
        if not data:
            return False
        
        # Check if transformation is needed
        has_storage = 'storage_url' in data
        has_cloud = 'cloud_url' in data
        
        if not (has_storage or has_cloud):
            return False
        
        # Transform
        transformed = transform_record(data)
        
        # Save YAML
        with open(file_path, 'w', encoding='utf-8') as f:
            yaml.dump(transformed, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        
        return True
    except Exception as e:
        print(f"Error processing {file_path}: {e}", file=sys.stderr)
        return False


def main():
    """Main function to process all record YAML files."""
    project_root = Path(__file__).resolve().parent.parent.parent
    records_dir = project_root / 'data' / 'records'
    
    if not records_dir.exists():
        print(f"Records directory not found: {records_dir}", file=sys.stderr)
        sys.exit(1)
    
    # Find all YAML files
    yaml_files = list(records_dir.rglob('*.yaml'))
    
    print(f"Found {len(yaml_files)} YAML files to process")
    
    processed = 0
    skipped = 0
    errors = 0
    
    for yaml_file in yaml_files:
        if process_yaml_file(yaml_file):
            processed += 1
        else:
            skipped += 1
    
    print(f"\nTransformation complete:")
    print(f"  Processed: {processed}")
    print(f"  Skipped (no URLs): {skipped}")
    print(f"  Errors: {errors}")


if __name__ == '__main__':
    main()

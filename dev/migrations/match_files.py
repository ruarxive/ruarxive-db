#!/usr/bin/env python3
"""
Match filelists data to records based on URL domain and directory patterns.
"""

import json
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional
from urllib.parse import urlparse
from collections import defaultdict

try:
    import zstandard as zstd
    HAS_ZSTD = True
except ImportError:
    HAS_ZSTD = False
    print("Warning: zstandard not available. File matching will be skipped.")


def extract_domain(url: str) -> Optional[str]:
    """Extract domain from URL."""
    if not url:
        return None
    try:
        parsed = urlparse(url)
        domain = parsed.netloc or parsed.path.split('/')[0]
        # Remove www. prefix
        if domain.startswith('www.'):
            domain = domain[4:]
        return domain.lower()
    except Exception:
        return None


def load_jsonl_zst(file_path: Path) -> List[Dict]:
    """Load compressed JSONL file."""
    if not HAS_ZSTD:
        return []
    
    files = []
    dctx = zstd.ZstdDecompressor()
    
    with open(file_path, 'rb') as f:
        with dctx.stream_reader(f) as reader:
            for line in reader:
                try:
                    line_str = line.decode('utf-8').strip()
                    if line_str:
                        files.append(json.loads(line_str))
                except json.JSONDecodeError:
                    continue
    
    return files


def match_file_to_record(file_path: str, records: Dict[str, Dict]) -> Optional[str]:
    """
    Try to match a file path to a record.
    Returns record ID if match found, None otherwise.
    """
    # Extract potential domain from file path
    # Path format: /pool2/archive/public/webcollect2021/site.com/index.html
    path_parts = file_path.split('/')
    
    # Look for domain-like patterns in path
    for part in path_parts:
        # Skip common directory names
        if part in ['pool2', 'archive', 'public', '']:
            continue
        
        # Skip year-based directories
        if part.startswith('webcollect') and any(c.isdigit() for c in part):
            continue
        
        # Try to match as domain
        potential_domain = part.lower()
        if '.' in potential_domain:  # Looks like a domain
            # Try exact match
            for record_id, record in records.items():
                if record.get('domain') == potential_domain:
                    return record_id
            
            # Try partial match (subdomain handling)
            domain_parts = potential_domain.split('.')
            if len(domain_parts) >= 2:
                base_domain = '.'.join(domain_parts[-2:])  # Get last two parts
                for record_id, record in records.items():
                    if record.get('domain') == base_domain:
                        return record_id
    
    return None


def match_files_to_records(files: List[Dict], records: Dict[str, Dict]) -> Dict[str, List[Dict]]:
    """
    Match files to records.
    Returns dict mapping record_id to list of files.
    """
    matched = defaultdict(list)
    unmatched = []
    
    print(f"Matching {len(files)} files to {len(records)} records...")
    
    for file_info in files:
        file_path = file_info.get('path', '')
        record_id = match_file_to_record(file_path, records)
        
        if record_id:
            matched[record_id].append(file_info)
        else:
            unmatched.append(file_info)
    
    print(f"✓ Matched {sum(len(files) for files in matched.values())} files to {len(matched)} records")
    print(f"  {len(unmatched)} files could not be matched")
    
    return dict(matched), unmatched


def aggregate_file_stats(files: List[Dict]) -> Dict[str, Any]:
    """Calculate aggregate statistics for a list of files."""
    total_size = sum(f.get('size', 0) or 0 for f in files)
    source_dirs = set(f.get('source_directory', '') for f in files if f.get('source_directory'))
    
    return {
        'total_count': len(files),
        'total_size': total_size,
        'source_directories': sorted(list(source_dirs)),
    }


def main():
    """Main matching function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    normalized_dir = project_root / 'data' / 'normalized'
    filelists_dir = project_root / 'data' / 'filelists'
    
    # Load normalized records
    print("Loading normalized records...")
    with open(normalized_dir / 'plans.json', 'r', encoding='utf-8') as f:
        plans = json.load(f)
    
    # Create records dict keyed by ID
    records = {plan['id']: plan for plan in plans}
    
    # Find filelist files
    filelist_files = list(filelists_dir.glob('*.jsonl.zst'))
    if not filelist_files:
        print(f"No filelist files found in {filelists_dir}")
        return
    
    # Use the most recent filelist
    filelist_file = sorted(filelist_files)[-1]
    print(f"Loading files from {filelist_file.name}...")
    
    files = load_jsonl_zst(filelist_file)
    print(f"Loaded {len(files)} files")
    
    # Match files to records
    matched_files, unmatched_files = match_files_to_records(files, records)
    
    # Add file information to records
    print("Aggregating file statistics...")
    for record_id, record_files in matched_files.items():
        stats = aggregate_file_stats(record_files)
        records[record_id]['files'] = stats
        records[record_id]['files']['file_list'] = f"files/{record_id}_files.yaml"
    
    # Save updated records
    print("Saving matched records...")
    with open(normalized_dir / 'plans_with_files.json', 'w', encoding='utf-8') as f:
        json.dump(list(records.values()), f, ensure_ascii=False, indent=2)
    
    # Save file lists separately
    files_dir = project_root / 'data' / 'files'
    files_dir.mkdir(exist_ok=True)
    
    print("Saving file lists...")
    for record_id, record_files in matched_files.items():
        record = records[record_id]
        file_list_data = {
            'record_id': record_id,
            'record_name': record.get('name', ''),
            'record_url': record.get('url', ''),
            **aggregate_file_stats(record_files),
            'files': record_files[:1000],  # Limit to first 1000 for now
        }
        
        file_list_path = files_dir / f"{record_id}_files.json"
        with open(file_list_path, 'w', encoding='utf-8') as f:
            json.dump(file_list_data, f, ensure_ascii=False, indent=2)
    
    # Save unmatched files info
    if unmatched_files:
        print(f"Saving info about {len(unmatched_files)} unmatched files...")
        unmatched_stats = {
            'total_count': len(unmatched_files),
            'sample_paths': [f.get('path', '') for f in unmatched_files[:100]],
            'source_directories': sorted(set(f.get('source_directory', '') for f in unmatched_files if f.get('source_directory'))),
        }
        with open(normalized_dir / 'unmatched_files.json', 'w', encoding='utf-8') as f:
            json.dump(unmatched_stats, f, ensure_ascii=False, indent=2)
    
    print("✓ Matching complete")


if __name__ == '__main__':
    main()

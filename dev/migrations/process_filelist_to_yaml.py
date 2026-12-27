#!/usr/bin/env python3
"""
Process filelist JSONL.zst file and generate YAML records organized by collection.

This script processes files according to 5 different directory structure rules:
1. webcollect/webcollect2017-2025: subdir=collection, subdir inside=record
2. webtimedcoll: prespcamp2018=collection, YYYYMMDD subdirs contain records
3. webarchive: subdir=collection, subdir inside=record (Archive.org extraction)
4. mirrors/mirrors2010: each file=record, collection=webcollect (httrack archive)
5. datacollect: domain subdirs=records, collection=dataportals
"""

import json
import logging
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

try:
    import polars as pl
    HAS_POLARS = True
except ImportError:
    HAS_POLARS = False
    print("Error: polars is required. Install with: pip install polars")
    sys.exit(1)

try:
    import zstandard as zstd
    HAS_ZSTD = True
except ImportError:
    HAS_ZSTD = False
    print("Error: zstandard is required. Install with: pip install zstandard")
    sys.exit(1)

try:
    import yaml
except ImportError:
    print("Error: pyyaml is required. Install with: pip install pyyaml")
    sys.exit(1)

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))
from generate_yaml import sanitize_slug

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Target source directories from dirlist.txt lines 10-19
TARGET_DIRS = [
    'webcollect',
    'webcollect2017',
    'webcollect2018',
    'webcollect2019',
    'webcollect2020',
    'webcollect2021',
    'webcollect2022',
    'webcollect2023',
    'webcollect2024',
    'webcollect2025',
    'webtimedcoll',
    'webarchive',
    'mirrors',
    'mirrors2010',
    'datacollect',
]

# Path prefix to replace for URL generation
PATH_PREFIX = '/pool2/archive/public'
URL_PREFIX = 'https://cdn.ruarxive.org/public'


def load_filelist(file_path: Path) -> pl.DataFrame:
    """Load and decompress JSONL.zst file using Polars."""
    if not HAS_ZSTD:
        raise ImportError("zstandard is required to load compressed filelists")
    if not HAS_POLARS:
        raise ImportError("polars is required to load filelists")
    
    if not file_path.exists():
        raise FileNotFoundError(f"Filelist not found: {file_path}")
    
    logger.info(f"Loading filelist from {file_path}...")
    
    dctx = zstd.ZstdDecompressor()
    files = []
    line_count = 0
    error_count = 0
    
    try:
        with open(file_path, 'rb') as f:
            with dctx.stream_reader(f) as reader:
                buffer = b''
                chunk_size = 1024 * 1024  # 1MB chunks
                
                while True:
                    chunk = reader.read(chunk_size)
                    if not chunk:
                        break
                    
                    buffer += chunk
                    # Process complete lines
                    while b'\n' in buffer:
                        line, buffer = buffer.split(b'\n', 1)
                        line_count += 1
                        if line.strip():
                            try:
                                files.append(json.loads(line.decode('utf-8')))
                            except json.JSONDecodeError as e:
                                error_count += 1
                                if error_count <= 10:  # Log first 10 errors
                                    logger.warning(f"Skipping malformed JSON line {line_count}: {e}")
                            except UnicodeDecodeError as e:
                                error_count += 1
                                if error_count <= 10:
                                    logger.warning(f"Skipping line {line_count} with encoding error: {e}")
                
                # Process remaining buffer
                if buffer.strip():
                    line_count += 1
                    try:
                        files.append(json.loads(buffer.decode('utf-8')))
                    except (json.JSONDecodeError, UnicodeDecodeError) as e:
                        error_count += 1
                        logger.warning(f"Skipping final buffer: {e}")
    except Exception as e:
        logger.error(f"Error loading filelist: {e}")
        raise
    
    logger.info(f"Loaded {len(files)} files (skipped {error_count} errors)")
    
    if not files:
        raise ValueError("No valid files found in filelist")
    
    # Convert to Polars DataFrame
    try:
        df = pl.DataFrame(files)
    except Exception as e:
        logger.error(f"Error creating DataFrame: {e}")
        raise
    
    # Ensure required fields exist
    if 'path' not in df.columns:
        raise ValueError("Required field 'path' not found in filelist")
    
    if 'filename' not in df.columns:
        # Extract from path
        df = df.with_columns([
            pl.col('path').str.split('/').list.last().alias('filename')
        ])
    
    # Ensure size field exists and is numeric
    if 'size' in df.columns:
        df = df.with_columns([
            pl.col('size').fill_null(0).cast(pl.Int64, strict=False).fill_null(0)
        ])
    else:
        df = df.with_columns([
            pl.lit(0).alias('size').cast(pl.Int64)
        ])
    
    # Ensure source_directory exists
    if 'source_directory' not in df.columns:
        df = df.with_columns([
            pl.lit('unknown').alias('source_directory')
        ])
    
    return df


def path_to_url(path: str) -> str:
    """Convert file path to URL by replacing path prefix."""
    if path.startswith(PATH_PREFIX):
        return path.replace(PATH_PREFIX, URL_PREFIX, 1)
    return path


def extract_domain_from_dirname(dirname: str) -> Optional[str]:
    """Extract domain from directory name that may have prefix/suffix."""
    if not dirname:
        return None
    
    # Remove common prefixes/suffixes
    dirname = dirname.strip()
    
    # Try to find domain pattern (contains dots)
    # Look for the part that looks like a domain
    parts = dirname.split('_')
    for part in parts:
        if '.' in part and not part.startswith('.'):
            domain = part.lower()
            if domain.startswith('www.'):
                domain = domain[4:]
            return domain
    
    # If no underscore, check if whole thing is domain-like
    if '.' in dirname and not dirname.startswith('.'):
        domain = dirname.lower()
        if domain.startswith('www.'):
            domain = domain[4:]
        return domain
    
    return None


def extract_domain_from_filename(filename: str) -> Optional[str]:
    """Extract domain from filename (for mirrors)."""
    if not filename:
        return None
    
    # Remove common extensions
    name = filename
    for ext in ['.tar.gz', '.tar', '.zip', '.7z', '.gz']:
        if name.endswith(ext):
            name = name[:-len(ext)]
            break
    
    # Remove date/time patterns (e.g., _17Sep2016_12:44_Sat)
    name = re.sub(r'_\d{1,2}[A-Za-z]{3}\d{4}_\d{1,2}:\d{2}_[A-Za-z]{3}', '', name)
    name = re.sub(r'_\d{8}', '', name)  # Remove YYYYMMDD patterns
    
    # Check if remaining name looks like a domain
    if '.' in name:
        domain = name.lower()
        if domain.startswith('www.'):
            domain = domain[4:]
        return domain
    
    return None


def domain_to_slug(domain: str) -> str:
    """Convert domain to filesystem-safe slug."""
    if not domain:
        return 'unknown'
    # Replace dots with hyphens
    slug = domain.lower().replace('.', '-')
    # Remove special characters
    slug = ''.join(c for c in slug if c.isalnum() or c == '-')
    return slug


def parse_webcollect_path(path: str, source_dir: str) -> Optional[Tuple[str, str, str]]:
    """
    Parse webcollect/webcollect2017-2025 path.
    Returns: (collection, record_dir, relative_path) or None
    Path pattern: /pool2/archive/public/{source_dir}/{collection}/{record_dir}/...
    """
    if not path.startswith(PATH_PREFIX):
        return None
    
    # Remove prefix
    rel_path = path[len(PATH_PREFIX):].lstrip('/')
    parts = rel_path.split('/')
    
    # Should be: source_dir, collection, record_dir, ...files
    if len(parts) < 3:
        return None
    
    if parts[0] != source_dir:
        return None
    
    collection = parts[1]
    record_dir = parts[2]
    
    return (collection, record_dir, rel_path)


def parse_webtimedcoll_path(path: str) -> Optional[Tuple[str, str, str]]:
    """
    Parse webtimedcoll path.
    Returns: (collection, record_dir, relative_path) or None
    Path pattern: /pool2/archive/public/webtimedcoll/prespcamp2018/{YYYYMMDD}/{record_dir}/...
    """
    if not path.startswith(PATH_PREFIX):
        return None
    
    rel_path = path[len(PATH_PREFIX):].lstrip('/')
    parts = rel_path.split('/')
    
    # Should be: webtimedcoll, prespcamp2018, YYYYMMDD, record_dir, ...files
    if len(parts) < 4:
        return None
    
    if parts[0] != 'webtimedcoll' or parts[1] != 'prespcamp2018':
        return None
    
    collection = 'prespcamp2018'
    # Skip YYYYMMDD (parts[2])
    record_dir = parts[3]
    
    return (collection, record_dir, rel_path)


def parse_webarchive_path(path: str) -> Optional[Tuple[str, str, str]]:
    """
    Parse webarchive path.
    Returns: (collection, record_dir, relative_path) or None
    Path pattern: /pool2/archive/public/webarchive/{collection}/{record_dir}/...
    """
    if not path.startswith(PATH_PREFIX):
        return None
    
    rel_path = path[len(PATH_PREFIX):].lstrip('/')
    parts = rel_path.split('/')
    
    # Should be: webarchive, collection, record_dir, ...files
    if len(parts) < 3:
        return None
    
    if parts[0] != 'webarchive':
        return None
    
    collection = parts[1]
    record_dir = parts[2]
    
    return (collection, record_dir, rel_path)


def parse_mirrors_path(path: str, source_dir: str) -> Optional[Tuple[str, str, str]]:
    """
    Parse mirrors/mirrors2010 path.
    Returns: (collection, filename, relative_path) or None
    Path pattern: /pool2/archive/public/{source_dir}/.../{filename}
    Each file is a record.
    """
    if not path.startswith(PATH_PREFIX):
        return None
    
    rel_path = path[len(PATH_PREFIX):].lstrip('/')
    parts = rel_path.split('/')
    
    if len(parts) < 2:
        return None
    
    if parts[0] != source_dir:
        return None
    
    # Collection is always 'webcollect' for mirrors
    collection = 'webcollect'
    # Filename is the last part
    filename = parts[-1]
    
    return (collection, filename, rel_path)


def parse_datacollect_path(path: str) -> Optional[Tuple[str, str, str]]:
    """
    Parse datacollect path.
    Returns: (collection, record_dir, relative_path) or None
    Path pattern: /pool2/archive/public/datacollect/{domain}/{YYYYMMDD}/...
    """
    if not path.startswith(PATH_PREFIX):
        return None
    
    rel_path = path[len(PATH_PREFIX):].lstrip('/')
    parts = rel_path.split('/')
    
    # Should be: datacollect, domain, YYYYMMDD, ...files
    if len(parts) < 3:
        return None
    
    if parts[0] != 'datacollect':
        return None
    
    # Collection is always 'dataportals'
    collection = 'dataportals'
    # Domain is the record
    record_dir = parts[1]
    
    return (collection, record_dir, rel_path)


def process_files(df: pl.DataFrame) -> Dict[str, Dict[str, Any]]:
    """
    Process files and group by collection and record.
    Returns: {collection_slug: {record_id: record_data}}
    """
    logger.info("Processing files and grouping by collection/record...")
    
    # Filter by target directories
    df_filtered = df.filter(pl.col('source_directory').is_in(TARGET_DIRS))
    logger.info(f"Filtered to {len(df_filtered)} files from target directories")
    
    # Convert to dicts for processing
    files = df_filtered.to_dicts()
    
    # Group files by collection and record
    # Structure: {collection_slug: {record_id: {files: [...], metadata: {...}}}}
    collections = defaultdict(lambda: defaultdict(lambda: {'files': [], 'metadata': {}}))
    
    for file_info in files:
        source_dir = file_info.get('source_directory', '')
        path = file_info.get('path', '')
        
        if not path:
            continue
        
        parsed = None
        collection = None
        record_key = None  # Can be record_dir or filename
        
        # Parse according to source directory
        if source_dir in ['webcollect', 'webcollect2017', 'webcollect2018', 'webcollect2019',
                          'webcollect2020', 'webcollect2021', 'webcollect2022', 'webcollect2023',
                          'webcollect2024', 'webcollect2025']:
            parsed = parse_webcollect_path(path, source_dir)
            if parsed:
                collection, record_key, _ = parsed
        
        elif source_dir == 'webtimedcoll':
            parsed = parse_webtimedcoll_path(path)
            if parsed:
                collection, record_key, _ = parsed
        
        elif source_dir == 'webarchive':
            parsed = parse_webarchive_path(path)
            if parsed:
                collection, record_key, _ = parsed
        
        elif source_dir in ['mirrors', 'mirrors2010']:
            parsed = parse_mirrors_path(path, source_dir)
            if parsed:
                collection, record_key, _ = parsed
        
        elif source_dir == 'datacollect':
            parsed = parse_datacollect_path(path)
            if parsed:
                collection, record_key, _ = parsed
        
        if not parsed:
            logger.debug(f"Could not parse path: {path}")
            continue
        
        # Extract domain and create record ID
        domain = None
        if source_dir in ['mirrors', 'mirrors2010']:
            # For mirrors, extract domain from filename
            domain = extract_domain_from_filename(record_key)
        else:
            # For others, extract domain from record directory name
            domain = extract_domain_from_dirname(record_key)
        
        if not domain:
            # Use record_key as fallback
            domain = record_key
        
        record_id = domain_to_slug(domain)
        collection_slug = sanitize_slug(collection)
        
        # Add file to collection/record
        file_data = {
            'name': file_info.get('filename', ''),
            'path': path,
            'url': path_to_url(path),
            'size': file_info.get('size', 0) or 0,
        }
        
        if 'modified' in file_info and file_info.get('modified'):
            file_data['modified'] = file_info['modified']
        
        # Determine resource type
        resource_type = ''
        if source_dir == 'webarchive':
            resource_type = 'Archive.org extraction'
        elif source_dir in ['mirrors', 'mirrors2010']:
            resource_type = 'httrack archive'
        
        file_data['type'] = resource_type
        
        collections[collection_slug][record_id]['files'].append(file_data)
        
        # Update metadata
        if 'metadata' not in collections[collection_slug][record_id]:
            collections[collection_slug][record_id]['metadata'] = {
                'domain': domain,
                'name': domain,  # Default name is domain
                'collection': collection,
            }
    
    logger.info(f"Grouped into {len(collections)} collections")
    for coll_slug, records in collections.items():
        logger.info(f"  {coll_slug}: {len(records)} records")
    
    return collections


def generate_record_yaml(record_id: str, record_data: Dict, collection_slug: str, output_dir: Path) -> Path:
    """Generate YAML file for a record."""
    files = record_data['files']
    metadata = record_data['metadata']
    
    # Build record object
    record = {
        'id': record_id,
        'name': metadata.get('name', record_id),
        'domain': metadata.get('domain', ''),
        'collection': {
            'slug': collection_slug,
            'name': metadata.get('collection', collection_slug),
        },
        'resources': files,
    }
    
    # Create output directory
    record_dir = output_dir / collection_slug
    record_dir.mkdir(parents=True, exist_ok=True)
    
    # Write YAML file
    output_file = record_dir / f"{record_id}.yaml"
    with open(output_file, 'w', encoding='utf-8') as f:
        yaml.dump(record, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    
    return output_file


def main():
    """Main processing function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    filelist_path = project_root / 'data' / 'filelists' / 'files_20251213_174144.jsonl.zst'
    output_dir = project_root / 'data' / 'prepared'
    
    if not filelist_path.exists():
        logger.error(f"Filelist not found: {filelist_path}")
        sys.exit(1)
    
    # Create output directory
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Load filelist
    logger.info("Step 1: Loading filelist...")
    df = load_filelist(filelist_path)
    
    # Process files
    logger.info("Step 2: Processing files...")
    collections = process_files(df)
    
    # Generate YAML files
    logger.info("Step 3: Generating YAML files...")
    total_records = 0
    for collection_slug, records in collections.items():
        logger.info(f"  Processing collection: {collection_slug} ({len(records)} records)")
        for record_id, record_data in records.items():
            generate_record_yaml(record_id, record_data, collection_slug, output_dir)
            total_records += 1
    
    logger.info(f"\n✓ Complete! Generated {total_records} record files in {len(collections)} collections")
    logger.info(f"  Output directory: {output_dir}")


if __name__ == '__main__':
    main()

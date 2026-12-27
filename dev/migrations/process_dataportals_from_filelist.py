#!/usr/bin/env python3
"""
Process dataportals filelist and generate YAML records.

This script processes files from the datacollect directory that follow the pattern:
/pool2/archive/public/datacollect/{domain}/{YYYYMMDD}/...files

Each domain+date combination becomes a separate record in the "dataportals" collection.
"""

import json
import logging
import re
import sys
from collections import defaultdict
from datetime import datetime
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

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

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
    
    return df


def path_to_url(path: str) -> str:
    """Convert file path to URL by replacing path prefix."""
    if path.startswith(PATH_PREFIX):
        return path.replace(PATH_PREFIX, URL_PREFIX, 1)
    return path


def parse_datacollect_path(path: str) -> Optional[Tuple[str, str]]:
    """
    Parse datacollect path with domain/date pattern.
    Returns: (domain, date_YYYYMMDD) or None
    Path pattern: /pool2/archive/public/datacollect/{domain}/{YYYYMMDD}/...files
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
    
    domain = parts[1]
    date_str = parts[2]
    
    # Validate date format (YYYYMMDD)
    if not re.match(r'^\d{8}$', date_str):
        return None
    
    return (domain, date_str)


def domain_to_slug(domain: str) -> str:
    """Convert domain to filesystem-safe slug."""
    if not domain:
        return 'unknown'
    # Replace dots with hyphens
    slug = domain.lower().replace('.', '-')
    # Remove special characters
    slug = ''.join(c for c in slug if c.isalnum() or c == '-')
    return slug


def date_YYYYMMDD_to_ISO(date_str: str) -> str:
    """Convert YYYYMMDD to ISO format YYYY-MM-DD."""
    try:
        dt = datetime.strptime(date_str, '%Y%m%d')
        return dt.strftime('%Y-%m-%d')
    except ValueError:
        return date_str


def get_file_extension(filename: str) -> str:
    """Extract file extension from filename."""
    if not filename:
        return ''
    
    # Handle multi-part extensions like .tar.gz, .warc.gz
    if filename.endswith('.tar.gz'):
        return '.tar.gz'
    elif filename.endswith('.warc.gz'):
        return '.warc.gz'
    elif filename.endswith('.cdx.gz'):
        return '.cdx.gz'
    elif filename.endswith('.warc.xz'):
        return '.warc.xz'
    elif filename.endswith('.cdx.xz'):
        return '.cdx.xz'
    elif filename.endswith('.log.xz'):
        return '.log.xz'
    elif filename.endswith('.log.gz'):
        return '.log.gz'
    
    # Get standard extension
    parts = filename.rsplit('.', 1)
    if len(parts) > 1:
        return '.' + parts[-1]
    
    return ''


def get_resource_type(filename: str) -> str:
    """Determine resource type from filename."""
    if not filename:
        return ''
    
    filename_lower = filename.lower()
    
    # Check in order of specificity
    if filename_lower.endswith('wpull.db'):
        return 'wpull database'
    
    if filename_lower.endswith('.log.xz') or filename_lower.endswith('.log.gz') or filename_lower.endswith('.log'):
        return 'wpull log'
    
    if filename_lower.endswith('.warc.xz') or filename_lower.endswith('.warc.gz') or filename_lower.endswith('.warc'):
        return 'WARC'
    
    if filename_lower.endswith('.cdx.xz') or filename_lower.endswith('.cdx.gz') or filename_lower.endswith('.cdx'):
        return 'CDX'
    
    return ''


def process_files(df: pl.DataFrame) -> Dict[Tuple[str, str], List[Dict]]:
    """
    Process files and group by domain and date.
    Returns: {(domain, date_YYYYMMDD): [file_info, ...]}
    """
    logger.info("Processing files and grouping by domain/date...")
    
    # Filter for datacollect paths with domain/date pattern
    files = df.to_dicts()
    
    # Group files by domain and date, using set to track unique files by URL
    grouped = defaultdict(lambda: {'files': [], 'seen_urls': set()})
    processed_count = 0
    skipped_count = 0
    duplicate_count = 0
    
    for file_info in files:
        path = file_info.get('path', '')
        
        if not path:
            skipped_count += 1
            continue
        
        parsed = parse_datacollect_path(path)
        if not parsed:
            skipped_count += 1
            continue
        
        domain, date_str = parsed
        processed_count += 1
        
        # Build file resource data (ignore gid, uid)
        filename = file_info.get('filename', '')
        file_url = path_to_url(path)
        
        # Check for duplicates by URL
        key = (domain, date_str)
        if file_url in grouped[key]['seen_urls']:
            duplicate_count += 1
            continue
        
        grouped[key]['seen_urls'].add(file_url)
        
        file_data = {
            'name': filename,
            'url': file_url,
            'size': file_info.get('size', 0) or 0,
        }
        
        # Add modified timestamp if available
        if 'modified' in file_info and file_info.get('modified'):
            file_data['modified'] = file_info['modified']
        
        # Determine resource type and extension
        file_data['type'] = get_resource_type(filename)
        extension = get_file_extension(filename)
        if extension:
            file_data['extension'] = extension
        
        grouped[key]['files'].append(file_data)
    
    # Convert to simple dict format
    result = {k: v['files'] for k, v in grouped.items()}
    
    logger.info(f"Processed {processed_count} files (skipped {skipped_count}, duplicates {duplicate_count})")
    logger.info(f"Grouped into {len(result)} domain+date combinations")
    
    return result


def generate_record_yaml(domain: str, date_str: str, files: List[Dict], 
                         collection_info: Dict, output_dir: Path) -> Path:
    """Generate YAML file for a record."""
    # Generate record ID: domain-slug-YYYYMMDD
    domain_slug = domain_to_slug(domain)
    record_id = f"{domain_slug}-{date_str}"
    
    # Generate name: domain (YYYY-MM-DD)
    date_iso = date_YYYYMMDD_to_ISO(date_str)
    name = f"{domain} ({date_iso})"
    
    # Calculate total size
    total_size = sum(f.get('size', 0) or 0 for f in files)
    
    # Build record object following the schema
    record = {
        'id': record_id,
        'name': name,
        'domain': domain,
        'url': f"https://{domain}",
        'created': date_iso,
        'date': date_iso,
        'collection': {
            'id': collection_info.get('id', 'dataportals'),
            'slug': collection_info.get('slug', 'dataportals'),
            'name': collection_info.get('name', 'Порталы открытых данных'),
        },
        'resources': files,
    }
    
    # Create output directory
    record_dir = output_dir / 'dataportals'
    record_dir.mkdir(parents=True, exist_ok=True)
    
    # Write YAML file
    output_file = record_dir / f"{record_id}.yaml"
    with open(output_file, 'w', encoding='utf-8') as f:
        yaml.dump(record, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    
    return output_file


def load_collection_info(project_root: Path) -> Dict:
    """Load dataportals collection info."""
    collection_file = project_root / 'data' / 'collections' / 'dataportals.yaml'
    
    if not collection_file.exists():
        logger.warning(f"Collection file not found: {collection_file}, using defaults")
        return {
            'id': 'dataportals',
            'slug': 'dataportals',
            'name': 'Порталы открытых данных',
        }
    
    try:
        with open(collection_file, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f) or {}
            return {
                'id': data.get('id', 'dataportals'),
                'slug': data.get('slug', 'dataportals'),
                'name': data.get('name', 'Порталы открытых данных'),
            }
    except Exception as e:
        logger.warning(f"Error loading collection file: {e}, using defaults")
        return {
            'id': 'dataportals',
            'slug': 'dataportals',
            'name': 'Порталы открытых данных',
        }


def update_collection(project_root: Path, new_records: List[Dict], records_dir: Path) -> bool:
    """Update dataportals collection YAML with new records, merging with existing ones."""
    collection_file = project_root / 'data' / 'collections' / 'dataportals.yaml'
    
    if not collection_file.exists():
        logger.warning(f"Collection file not found: {collection_file}")
        return False
    
    try:
        with open(collection_file, 'r', encoding='utf-8') as f:
            collection_data = yaml.safe_load(f) or {}
    except Exception as e:
        logger.error(f"Error loading collection file: {e}")
        return False
    
    # Merge with existing records (keep existing, add new ones)
    existing_records = collection_data.get('records', [])
    existing_ids = {r.get('id') for r in existing_records if r.get('id')}
    
    # Add new records that don't already exist
    for new_record in new_records:
        if new_record.get('id') not in existing_ids:
            existing_records.append(new_record)
            existing_ids.add(new_record.get('id'))
    
    # Update records list
    collection_data['records'] = existing_records
    
    # Update num_records
    collection_data['num_records'] = len(existing_records)
    
    # Calculate file statistics from actual record files
    total_count = 0
    total_size = 0
    source_directories = set()
    
    collection_records_dir = records_dir / 'dataportals'
    if collection_records_dir.exists():
        for record_file in collection_records_dir.glob('*.yaml'):
            try:
                with open(record_file, 'r', encoding='utf-8') as f:
                    record_data = yaml.safe_load(f) or {}
                    if 'resources' in record_data:
                        for resource in record_data['resources']:
                            total_count += 1
                            total_size += resource.get('size', 0) or 0
                            # Extract source directory from URL
                            url = resource.get('url', '')
                            if 'cdn.ruarxive.org/public/' in url:
                                parts = url.split('cdn.ruarxive.org/public/', 1)
                                if len(parts) > 1:
                                    path_parts = parts[1].split('/')
                                    if path_parts:
                                        source_directories.add(path_parts[0])
            except Exception as e:
                logger.warning(f"Error reading record file {record_file}: {e}")
    
    # Update files statistics
    if total_count > 0:
        collection_data['files'] = {
            'total_count': total_count,
            'total_size': total_size,
            'directories': sorted(list(source_directories)),
        }
    
    # Save updated collection
    try:
        with open(collection_file, 'w', encoding='utf-8') as f:
            yaml.dump(collection_data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        logger.info(f"Updated {collection_file.name}: {len(existing_records)} records, {total_count} files, {total_size:,} bytes")
        return True
    except Exception as e:
        logger.error(f"Error saving collection file: {e}")
        return False


def main():
    """Main processing function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    filelist_path = project_root / 'data' / 'filelists' / 'files_20251213_174144.jsonl.zst'
    output_dir = project_root / 'data' / 'records'
    
    if not filelist_path.exists():
        logger.error(f"Filelist not found: {filelist_path}")
        sys.exit(1)
    
    # Load collection info
    collection_info = load_collection_info(project_root)
    
    # Load filelist
    logger.info("Step 1: Loading filelist...")
    df = load_filelist(filelist_path)
    
    # Process files
    logger.info("Step 2: Processing files...")
    grouped_files = process_files(df)
    
    if not grouped_files:
        logger.warning("No files to process")
        sys.exit(0)
    
    # Generate YAML files
    logger.info("Step 3: Generating YAML files...")
    records = []
    total_records = 0
    
    for (domain, date_str), files in sorted(grouped_files.items()):
        try:
            output_file = generate_record_yaml(domain, date_str, files, collection_info, output_dir)
            total_records += 1
            
            # Build record entry for collection
            date_iso = date_YYYYMMDD_to_ISO(date_str)
            record_entry = {
                'id': f"{domain_to_slug(domain)}-{date_str}",
                'name': f"{domain} ({date_iso})",
                'url': f"https://{domain}",
                'domain': domain,
            }
            records.append(record_entry)
            
            logger.debug(f"Generated {output_file.name}")
        except Exception as e:
            logger.error(f"Error generating record for {domain}-{date_str}: {e}")
    
    logger.info(f"Generated {total_records} record files")
    
    # Update collection
    logger.info("Step 4: Updating collection metadata...")
    if update_collection(project_root, records, output_dir):
        logger.info("Collection updated successfully")
    else:
        logger.warning("Failed to update collection")
    
    logger.info(f"\n✓ Complete! Generated {total_records} record files")
    logger.info(f"  Output directory: {output_dir / 'dataportals'}")


if __name__ == '__main__':
    main()

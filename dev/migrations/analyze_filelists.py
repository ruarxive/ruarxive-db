#!/usr/bin/env python3
"""
Analyze filelists to identify collections and datasets, match to existing records,
and generate/update collections and records with size metadata.
"""

import json
import logging
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from urllib.parse import urlparse
from collections import defaultdict
from datetime import datetime
import re

try:
    import zstandard as zstd
    HAS_ZSTD = True
except ImportError:
    HAS_ZSTD = False
    print("Warning: zstandard not available.")

try:
    import polars as pl
    HAS_POLARS = True
except ImportError:
    HAS_POLARS = False
    pl = None  # For type hints
    print("Warning: polars not available.")

try:
    import duckdb
    HAS_DUCKDB = True
except ImportError:
    HAS_DUCKDB = False
    print("Warning: duckdb not available.")

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))
from match_files import extract_domain, match_file_to_record
from generate_yaml import generate_collection_yaml, generate_record_yaml, generate_file_list_yaml, sanitize_slug


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def load_filelist(file_path: Path):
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
        # Try to extract from path using string operations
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


def extract_directory(path: str) -> str:
    """Extract directory path from full file path."""
    return str(Path(path).parent)


def extract_domain_from_path(path: str) -> Optional[str]:
    """Extract domain from file path."""
    if not path:
        return None
    
    # Extract potential domain from path
    # Path format: /pool2/archive/public/webcollect/rosfinnadzor/r26.rosfinnadzor.ru/file.warc.gz
    path_parts = path.split('/')
    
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
        if '.' in potential_domain and not potential_domain.startswith('.'):
            # Remove www. prefix if present
            if potential_domain.startswith('www.'):
                potential_domain = potential_domain[4:]
            return potential_domain
    
    return None


def group_files_by_directory(df) -> Dict[str, List[Dict]]:
    """Group files by directory path (datasets)."""
    logger.info("Grouping files by directory path...")
    
    try:
        # Add directory column - extract everything before the last /
        # Split by / and take all but the last element, then join back
        df = df.with_columns([
            pl.col('path').str.split('/').list.slice(0, -1).list.join('/').alias('directory')
        ])
        
        # Remove rows with null directory
        df = df.filter(pl.col('directory').is_not_null())
        
        # Get unique directories
        unique_dirs = df.select('directory').unique().to_series().to_list()
        
        datasets = {}
        for directory in unique_dirs:
            if not directory:
                continue
            try:
                # Filter dataframe by directory
                dir_files = df.filter(pl.col('directory') == directory)
                files = dir_files.to_dicts()
                if files:
                    datasets[directory] = files
            except Exception as e:
                logger.warning(f"Error processing directory {directory}: {e}")
                continue
        
        logger.info(f"Grouped into {len(datasets)} datasets")
        return datasets
    except Exception as e:
        logger.error(f"Error grouping files by directory: {e}")
        raise


def calculate_file_stats(files: List[Dict]) -> Dict[str, Any]:
    """Calculate aggregate statistics for a list of files."""
    if not files:
        return {
            'total_count': 0,
            'total_size': 0,
            'source_directories': [],
            'file_types': {
                'warc': {'count': 0, 'size': 0},
                'cdx': {'count': 0, 'size': 0},
                'log': {'count': 0, 'size': 0},
            }
        }
    
    total_size = 0
    source_dirs = set()
    
    warc_count = 0
    cdx_count = 0
    log_count = 0
    warc_size = 0
    cdx_size = 0
    log_size = 0
    
    for f in files:
        # Safely get size
        try:
            size = int(f.get('size', 0) or 0)
        except (ValueError, TypeError):
            size = 0
        total_size += size
        
        # Get source directory
        src_dir = f.get('source_directory', '')
        if src_dir:
            source_dirs.add(src_dir)
        
        # Check file type
        filename = f.get('filename', '').lower()
        if '.warc' in filename:
            warc_count += 1
            warc_size += size
        if '.cdx' in filename:
            cdx_count += 1
            cdx_size += size
        if '.log' in filename:
            log_count += 1
            log_size += size
    
    stats = {
        'total_count': len(files),
        'total_size': total_size,
        'source_directories': sorted(list(source_dirs)),
        'file_types': {
            'warc': {'count': warc_count, 'size': warc_size},
            'cdx': {'count': cdx_count, 'size': cdx_size},
            'log': {'count': log_count, 'size': log_size},
        }
    }
    
    return stats


def match_dataset_to_record(dataset: Dict, existing_records: Dict[str, Dict]) -> Optional[str]:
    """Fuzzy match dataset to existing record by domain."""
    files = dataset.get('files', [])
    if not files:
        return None
    
    # Try to match each file in the dataset
    for file_info in files:
        file_path = file_info.get('path', '')
        if not file_path:
            continue
        
        # Use existing matching logic
        record_id = match_file_to_record(file_path, existing_records)
        if record_id:
            return record_id
        
        # Also try domain extraction from path
        domain = extract_domain_from_path(file_path)
        if domain:
            # Try exact match
            for rec_id, record in existing_records.items():
                if record.get('domain') == domain:
                    return rec_id
            
            # Try base domain match (subdomain handling)
            domain_parts = domain.split('.')
            if len(domain_parts) >= 2:
                base_domain = '.'.join(domain_parts[-2:])
                for rec_id, record in existing_records.items():
                    if record.get('domain') == base_domain:
                        return rec_id
    
    return None


def group_datasets_by_source(datasets: Dict[str, List[Dict]]) -> Dict[str, List[Dict]]:
    """Group datasets by source_directory (collections)."""
    logger.info("Grouping datasets by source directory...")
    
    collections = defaultdict(list)
    
    for directory, files in datasets.items():
        # Get source_directory from files
        source_dirs = set(f.get('source_directory', '') for f in files if f.get('source_directory'))
        
        # Use the most common source_directory, or first available
        source_dir = None
        if source_dirs:
            # Count occurrences
            source_counts = defaultdict(int)
            for f in files:
                src = f.get('source_directory', '')
                if src:
                    source_counts[src] += 1
            if source_counts:
                source_dir = max(source_counts.items(), key=lambda x: x[1])[0]
        
        if not source_dir:
            source_dir = 'unknown'
        
        dataset_info = {
            'directory': directory,
            'files': files,
            'source_directory': source_dir,
        }
        collections[source_dir].append(dataset_info)
    
    logger.info(f"Grouped into {len(collections)} collections")
    return dict(collections)


def generate_record_id(directory: str, domain: Optional[str] = None) -> str:
    """Generate a record ID from directory or domain."""
    if domain:
        # Use domain as base for ID
        slug = domain.replace('.', '-').replace('_', '-')
        return sanitize_slug(slug)
    else:
        # Use directory path
        # Extract meaningful part from directory
        parts = directory.split('/')
        for part in reversed(parts):
            if part and part not in ['pool2', 'archive', 'public', '']:
                if '.' in part:
                    slug = part.replace('.', '-')
                    return sanitize_slug(slug)
                else:
                    return sanitize_slug(part)
    
    return sanitize_slug(directory)


def update_or_create_record(dataset: Dict, record_id: Optional[str], existing_records: Dict[str, Dict], 
                            collections: Dict[str, Dict]) -> Dict:
    """Create or update record with file metadata."""
    files = dataset.get('files', [])
    directory = dataset.get('directory', '')
    source_dir = dataset.get('source_directory', '')
    
    # Calculate file stats
    stats = calculate_file_stats(files)
    
    # Extract domain from files
    domain = None
    for file_info in files:
        path = file_info.get('path', '')
        if path:
            domain = extract_domain_from_path(path)
            if domain:
                break
    
    # Generate record ID if not provided
    if not record_id:
        record_id = generate_record_id(directory, domain)
        # Ensure uniqueness
        counter = 1
        original_id = record_id
        while record_id in existing_records:
            record_id = f"{original_id}-{counter}"
            counter += 1
    
    # Get or create record
    if record_id in existing_records:
        record = existing_records[record_id].copy()
        logger.info(f"Updating existing record: {record_id}")
    else:
        record = {
            'id': record_id,
            'name': domain or directory.split('/')[-1] or 'Unknown',
        }
        logger.info(f"Creating new record: {record_id}")
    
    # Update file information
    record['files'] = {
        'total_count': stats['total_count'],
        'total_size': stats['total_size'],
        'source_directories': stats['source_directories'],
        'file_list': f"files/{record_id}_files.yaml",
    }
    
    # Update domain if available
    if domain and 'domain' not in record:
        record['domain'] = domain
    
    # Update URL if domain available but no URL
    if domain and 'url' not in record:
        record['url'] = f"https://{domain}"
    
    # Set status if not present
    if 'status' not in record:
        record['status'] = 'собран'  # Default to "collected"
    
    # Set format based on file types
    if stats['file_types']['warc']['count'] > 0 and 'format' not in record:
        record['format'] = 'warc'
    
    return record


def update_or_create_collection(source_dir: str, datasets: List[Dict], existing_collections: Dict[str, Dict]) -> Dict:
    """Create or update collection."""
    collection_id = sanitize_slug(source_dir)
    
    # Get or create collection
    if collection_id in existing_collections:
        collection = existing_collections[collection_id].copy()
        logger.info(f"Updating existing collection: {collection_id}")
    else:
        collection = {
            'id': collection_id,
            'slug': collection_id,
            'name': source_dir.replace('_', ' ').title(),
        }
        logger.info(f"Creating new collection: {collection_id}")
    
    # Calculate aggregate stats
    total_files = 0
    total_size = 0
    all_dirs = set()
    dataset_count = len(datasets)
    
    for dataset in datasets:
        files = dataset.get('files', [])
        stats = calculate_file_stats(files)
        total_files += stats['total_count']
        total_size += stats['total_size']
        all_dirs.update(stats['source_directories'])
    
    collection['files'] = {
        'total_count': total_files,
        'total_size': total_size,
        'directories': sorted(list(all_dirs)),
    }
    
    collection['num_datasets'] = dataset_count
    
    return collection


def load_existing_records(project_root: Path) -> Dict[str, Dict]:
    """Load existing records from YAML files."""
    records_dir = project_root / 'data' / 'records'
    records = {}
    
    if not records_dir.exists():
        return records
    
    import yaml
    
    # Walk through all record files
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        try:
            with open(record_file, 'r', encoding='utf-8') as f:
                record_data = yaml.safe_load(f)
                if record_data and 'id' in record_data:
                    records[record_data['id']] = record_data
        except Exception as e:
            logger.warning(f"Error loading record from {record_file}: {e}")
    
    logger.info(f"Loaded {len(records)} existing records")
    return records


def load_existing_collections(project_root: Path) -> Dict[str, Dict]:
    """Load existing collections from YAML files."""
    collections_dir = project_root / 'data' / 'collections'
    collections = {}
    
    if not collections_dir.exists():
        return collections
    
    import yaml
    
    for collection_file in collections_dir.glob('*.yaml'):
        try:
            with open(collection_file, 'r', encoding='utf-8') as f:
                collection_data = yaml.safe_load(f)
                if collection_data and 'id' in collection_data:
                    collections[collection_data['id']] = collection_data
        except Exception as e:
            logger.warning(f"Error loading collection from {collection_file}: {e}")
    
    logger.info(f"Loaded {len(collections)} existing collections")
    return collections


def analyze_with_duckdb(df) -> Dict[str, Any]:
    """Use DuckDB for efficient analysis and aggregation."""
    if not HAS_DUCKDB:
        logger.warning("DuckDB not available, skipping DuckDB analysis")
        return {}
    
    logger.info("Running DuckDB analysis...")
    
    try:
        # Register Polars DataFrame with DuckDB
        conn = duckdb.connect()
        
        # Convert to Arrow for DuckDB
        arrow_table = df.to_arrow()
        conn.register('files', arrow_table)
        
        # Group files by directory and source_directory
        # Note: DuckDB doesn't have dirname function, so we'll use string manipulation
        query = """
        SELECT 
            regexp_replace(path, '/[^/]*$', '') as directory,
            source_directory,
            COUNT(*) as file_count,
            SUM(size) as total_size,
            COUNT(CASE WHEN LOWER(filename) LIKE '%.warc%' THEN 1 END) as warc_count,
            COUNT(CASE WHEN LOWER(filename) LIKE '%.cdx%' THEN 1 END) as cdx_count,
            COUNT(CASE WHEN LOWER(filename) LIKE '%.log%' THEN 1 END) as log_count,
            SUM(CASE WHEN LOWER(filename) LIKE '%.warc%' THEN size ELSE 0 END) as warc_size,
            SUM(CASE WHEN LOWER(filename) LIKE '%.cdx%' THEN size ELSE 0 END) as cdx_size,
            SUM(CASE WHEN LOWER(filename) LIKE '%.log%' THEN size ELSE 0 END) as log_size
        FROM files
        GROUP BY directory, source_directory
        ORDER BY total_size DESC
        """
        
        result = conn.execute(query).fetchdf()
        
        logger.info(f"DuckDB analysis complete: {len(result)} directory groups")
        
        return result.to_dict('records')
    except Exception as e:
        logger.warning(f"DuckDB analysis failed: {e}")
        return {}


def main():
    """Main analysis function."""
    try:
        project_root = Path(__file__).resolve().parent.parent.parent
        filelists_dir = project_root / 'data' / 'filelists'
        collections_dir = project_root / 'data' / 'collections'
        records_dir = project_root / 'data' / 'records'
        files_dir = project_root / 'data' / 'files'
        
        # Create output directories
        collections_dir.mkdir(parents=True, exist_ok=True)
        records_dir.mkdir(parents=True, exist_ok=True)
        files_dir.mkdir(parents=True, exist_ok=True)
        
        # Find filelist file
        filelist_file = filelists_dir / 'files_20251213_174144.jsonl.zst'
        if not filelist_file.exists():
            logger.error(f"Filelist not found: {filelist_file}")
            return 1
        
        # Load filelist
        logger.info("=" * 60)
        logger.info("Starting filelist analysis")
        logger.info("=" * 60)
        
        df = load_filelist(filelist_file)
        
        # Run DuckDB analysis if available
        if HAS_DUCKDB:
            try:
                duckdb_results = analyze_with_duckdb(df)
                if duckdb_results:
                    logger.info(f"DuckDB found {len(duckdb_results)} directory groups")
            except Exception as e:
                logger.warning(f"DuckDB analysis failed: {e}")
        
        # Group files by directory
        datasets = group_files_by_directory(df)
        
        if not datasets:
            logger.error("No datasets found after grouping")
            return 1
        
        # Group datasets by source directory (collections)
        collections_data = group_datasets_by_source(datasets)
        
        if not collections_data:
            logger.error("No collections found after grouping")
            return 1
        
        # Load existing records and collections
        existing_records = load_existing_records(project_root)
        existing_collections = load_existing_collections(project_root)
        
        # Process each collection
        updated_collections = {}
        updated_records = {}
        unmatched_datasets = []
        
        for source_dir, datasets_list in collections_data.items():
            logger.info(f"Processing collection: {source_dir} ({len(datasets_list)} datasets)")
            
            # Process each dataset in the collection
            collection_records = []
            
            for dataset in datasets_list:
                try:
                    # Try to match to existing record
                    record_id = match_dataset_to_record(dataset, existing_records)
                    
                    # Create or update record
                    record = update_or_create_record(dataset, record_id, existing_records, updated_collections)
                    updated_records[record['id']] = record
                    collection_records.append(record['id'])
                    
                    # Generate file list YAML
                    files = dataset.get('files', [])
                    if files:
                        try:
                            record_name = record.get('name', record['id'])
                            generate_file_list_yaml(record['id'], record_name, files, files_dir)
                        except Exception as e:
                            logger.warning(f"Error generating file list for {record['id']}: {e}")
                except Exception as e:
                    logger.error(f"Error processing dataset {dataset.get('directory', 'unknown')}: {e}")
                    unmatched_datasets.append(dataset)
                    continue
            
            # Create or update collection
            try:
                collection = update_or_create_collection(source_dir, datasets_list, existing_collections)
                collection['record_ids'] = collection_records
                updated_collections[collection['id']] = collection
            except Exception as e:
                logger.error(f"Error creating collection {source_dir}: {e}")
                continue
        
        if unmatched_datasets:
            logger.warning(f"{len(unmatched_datasets)} datasets could not be processed")
        
        # Generate YAML files
        logger.info("Generating YAML files...")
        
        import yaml
        
        # Generate collection YAML files
        for collection_id, collection in updated_collections.items():
            try:
                output_file = collections_dir / f"{collection_id}.yaml"
                with open(output_file, 'w', encoding='utf-8') as f:
                    yaml.dump(collection, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
                logger.info(f"Generated collection: {output_file}")
            except Exception as e:
                logger.error(f"Error generating collection {collection_id}: {e}")
        
        # Generate record YAML files
        for record_id, record in updated_records.items():
            try:
                # Determine collection subdirectory
                collection_id = record.get('collection', {}).get('id') if isinstance(record.get('collection'), dict) else None
                if not collection_id:
                    # Try to find collection from source_directory
                    source_dirs = record.get('files', {}).get('source_directories', [])
                    if source_dirs:
                        collection_id = sanitize_slug(source_dirs[0])
                
                if collection_id:
                    record_subdir = records_dir / collection_id
                    record_subdir.mkdir(exist_ok=True)
                    output_file = record_subdir / f"{record_id}.yaml"
                else:
                    output_file = records_dir / f"{record_id}.yaml"
                
                with open(output_file, 'w', encoding='utf-8') as f:
                    yaml.dump(record, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
                logger.info(f"Generated record: {output_file}")
            except Exception as e:
                logger.error(f"Error generating record {record_id}: {e}")
        
        logger.info("=" * 60)
        logger.info("✓ Analysis complete!")
        logger.info(f"  Collections: {len(updated_collections)}")
        logger.info(f"  Records: {len(updated_records)}")
        logger.info("=" * 60)
        
        return 0
    except Exception as e:
        logger.error(f"Fatal error in main: {e}", exc_info=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())

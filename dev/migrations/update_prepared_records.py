#!/usr/bin/env python3
"""
Update records in data/prepared and generate collection YAML files.

This script:
1. Removes path from resources (keeps only url)
2. Extracts and sets domain names from record names or resource URLs
3. Sets record URLs from domain names
4. Adds file extension attribute to resources
5. Generates collection YAML files from records
"""

import logging
import re
import sys
from collections import defaultdict, Counter
from pathlib import Path
from typing import Dict, List, Any, Optional
from urllib.parse import urlparse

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


def extract_domain_from_url(url: str) -> Optional[str]:
    """Extract domain from URL (handles both regular URLs and CDN URLs with domain in path)."""
    if not url:
        return None
    try:
        parsed = urlparse(url)
        
        # For CDN URLs, domain might be in the path
        # e.g., https://cdn.ruarxive.org/public/webcollect2017/goventerprises/frprf.ru-2017-06-28/...
        if 'cdn.ruarxive.org' in parsed.netloc:
            # Look for domain pattern in path
            path_parts = parsed.path.split('/')
            for part in path_parts:
                if not part:
                    continue
                # Check if part contains a domain pattern (has dots, not just numbers/dates)
                if '.' in part and not part.replace('.', '').replace('-', '').isdigit():
                    # Try to extract domain from part (might have date suffix like frprf.ru-2017-06-28)
                    # Look for pattern like domain.tld or domain.tld-something
                    domain_match = re.search(r'([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+)', part.lower())
                    if domain_match:
                        domain = domain_match.group(1)
                        # Remove www. prefix
                        if domain.startswith('www.'):
                            domain = domain[4:]
                        return domain
        
        # For regular URLs, extract from netloc
        domain = parsed.netloc or parsed.path.split('/')[0]
        # Remove www. prefix
        if domain.startswith('www.'):
            domain = domain[4:]
        # Remove port if present
        domain = domain.split(':')[0]
        return domain.lower()
    except Exception:
        return None


def extract_domain_from_text(text: str) -> Optional[str]:
    """Extract domain from text (name field)."""
    if not text:
        return None
    
    # Look for domain pattern (contains dots, not starting with dot)
    # Pattern: something like example.com or www.example.com
    domain_pattern = r'(?:www\.)?([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+)'
    matches = re.findall(domain_pattern, text.lower())
    
    if matches:
        # Return the first match that looks like a valid domain
        for match in matches:
            if '.' in match and len(match) > 3:
                domain = match.lower()
                if domain.startswith('www.'):
                    domain = domain[4:]
                return domain
    
    return None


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
    
    # Get standard extension
    parts = filename.rsplit('.', 1)
    if len(parts) > 1:
        return '.' + parts[-1]
    
    return ''


def update_record(record: Dict) -> Dict:
    """Update a single record: remove paths, extract domains, set URLs, add extensions."""
    # Remove path from resources
    if 'resources' in record:
        for resource in record['resources']:
            if 'path' in resource:
                del resource['path']
            
            # Add extension
            filename = resource.get('name', '')
            extension = get_file_extension(filename)
            if extension:
                resource['extension'] = extension
    
    # Extract domain
    domain = None
    
    # First, try to extract from record name
    if 'name' in record and record.get('name'):
        domain = extract_domain_from_text(record['name'])
    
    # If not found, try to extract from resource URLs
    if not domain and 'resources' in record:
        domains_found = []
        for resource in record.get('resources', []):
            url = resource.get('url', '')
            if url:
                extracted = extract_domain_from_url(url)
                if extracted:
                    domains_found.append(extracted)
        
        # Use the most common domain
        if domains_found:
            domain_counts = Counter(domains_found)
            domain = domain_counts.most_common(1)[0][0]
    
    # Set domain field
    if domain:
        record['domain'] = domain
        # Set record URL
        record['url'] = f'https://{domain}'
    
    return record


def load_all_records(prepared_dir: Path) -> Dict[str, List[Dict]]:
    """Load all record YAML files organized by collection."""
    logger.info(f"Loading records from {prepared_dir}...")
    
    collections = defaultdict(list)
    record_count = 0
    
    # Find all YAML files in collection subdirectories
    for collection_dir in prepared_dir.iterdir():
        if not collection_dir.is_dir():
            continue
        
        collection_slug = collection_dir.name
        
        for record_file in collection_dir.glob('*.yaml'):
            try:
                with open(record_file, 'r', encoding='utf-8') as f:
                    record = yaml.safe_load(f)
                    if record:
                        collections[collection_slug].append(record)
                        record_count += 1
            except Exception as e:
                logger.warning(f"Error loading {record_file}: {e}")
                continue
    
    logger.info(f"Loaded {record_count} records from {len(collections)} collections")
    return collections


def generate_collection_yaml(collection_slug: str, records: List[Dict], output_dir: Path) -> Path:
    """Generate collection YAML file from records."""
    # Get collection name from first record's collection.name, or use slug
    collection_name = collection_slug
    if records:
        first_record = records[0]
        if 'collection' in first_record and isinstance(first_record['collection'], dict):
            collection_name = first_record['collection'].get('name', collection_slug)
    
    # Calculate statistics
    total_files = 0
    total_size = 0
    source_directories = set()
    record_summaries = []
    
    for record in records:
        record_id = record.get('id', '')
        record_name = record.get('name', '')
        record_url = record.get('url', '')
        
        record_summaries.append({
            'id': record_id,
            'name': record_name,
            'url': record_url,
        })
        
        # Aggregate resource statistics
        if 'resources' in record:
            for resource in record['resources']:
                total_files += 1
                total_size += resource.get('size', 0) or 0
                
                # Extract source directory from URL
                url = resource.get('url', '')
                if url:
                    # URL format: https://cdn.ruarxive.org/public/{source_dir}/...
                    if 'cdn.ruarxive.org/public/' in url:
                        parts = url.split('cdn.ruarxive.org/public/', 1)
                        if len(parts) > 1:
                            path_parts = parts[1].split('/')
                            if path_parts:
                                source_dir = path_parts[0]
                                # Handle webcollect variants
                                if source_dir.startswith('webcollect') and any(c.isdigit() for c in source_dir):
                                    source_directories.add(source_dir)
                                elif source_dir in ['webtimedcoll', 'webarchive', 'mirrors', 'mirrors2010', 'datacollect']:
                                    source_directories.add(source_dir)
    
    # Build collection data
    collection_data = {
        'id': collection_slug,
        'slug': collection_slug,
        'name': collection_name,
        'num_records': len(records),
        'records': sorted(record_summaries, key=lambda x: x.get('name', '')),
    }
    
    # Add file statistics
    if total_files > 0:
        collection_data['files'] = {
            'total_count': total_files,
            'total_size': total_size,
            'directories': sorted(list(source_directories)),
        }
    
    # Write YAML file
    output_file = output_dir / f"{collection_slug}.yaml"
    with open(output_file, 'w', encoding='utf-8') as f:
        yaml.dump(collection_data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    
    return output_file


def main():
    """Main processing function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    prepared_dir = project_root / 'data' / 'prepared'
    collections_dir = project_root / 'data' / 'collections'
    
    if not prepared_dir.exists():
        logger.error(f"Prepared directory not found: {prepared_dir}")
        sys.exit(1)
    
    # Create collections directory
    collections_dir.mkdir(parents=True, exist_ok=True)
    
    # Step 1: Load all records
    logger.info("Step 1: Loading records...")
    collections = load_all_records(prepared_dir)
    
    # Step 2: Update records
    logger.info("Step 2: Updating records...")
    updated_count = 0
    for collection_slug, records in collections.items():
        logger.info(f"  Processing collection: {collection_slug} ({len(records)} records)")
        for record in records:
            updated_record = update_record(record)
            # Write updated record back
            record_id = updated_record.get('id', '')
            if record_id:
                record_file = prepared_dir / collection_slug / f"{record_id}.yaml"
                with open(record_file, 'w', encoding='utf-8') as f:
                    yaml.dump(updated_record, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
                updated_count += 1
    
    logger.info(f"  Updated {updated_count} records")
    
    # Step 3: Generate collection YAML files
    logger.info("Step 3: Generating collection YAML files...")
    collection_count = 0
    for collection_slug, records in collections.items():
        generate_collection_yaml(collection_slug, records, collections_dir)
        collection_count += 1
        logger.info(f"  Generated collection: {collection_slug} ({len(records)} records)")
    
    logger.info(f"\n✓ Complete! Updated {updated_count} records and generated {collection_count} collection files")
    logger.info(f"  Records: {prepared_dir}")
    logger.info(f"  Collections: {collections_dir}")


if __name__ == '__main__':
    main()

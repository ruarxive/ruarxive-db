#!/usr/bin/env python3
"""
Process dataportals web directory and generate YAML records.

This script crawls the web directory at https://cdn.ruarxive.org/public/dataportals/,
discovers domain and date subdirectories, fetches file metadata via HTTP, and generates
YAML records in data/records/dataportals/.
"""

import logging
import re
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from urllib.parse import urljoin, urlparse

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False
    print("Error: requests is required. Install with: pip install requests")
    sys.exit(1)

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False
    print("Error: beautifulsoup4 is required. Install with: pip install beautifulsoup4")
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

# Base URL for dataportals
BASE_URL = 'https://cdn.ruarxive.org/public/dataportals/'

# Request settings
REQUEST_TIMEOUT = 30
REQUEST_DELAY = 0.5  # Delay between requests to avoid rate limiting


def parse_apache_directory_listing(html: str) -> List[Dict]:
    """Parse Apache-style directory listing HTML (pre tag format)."""
    soup = BeautifulSoup(html, 'html.parser')
    items = []
    
    # Find pre tag containing the listing
    pre = soup.find('pre')
    if not pre:
        # Try table format as fallback
        table = soup.find('table')
        if table:
            rows = table.find_all('tr')
            for row in rows:
                cells = row.find_all('td')
                if len(cells) < 3:
                    continue
                
                link = cells[0].find('a')
                if not link:
                    continue
                
                href = link.get('href', '')
                name = link.get_text(strip=True)
                
                if name in ['../', 'Parent Directory', '..']:
                    continue
                
                if not name:
                    continue
                
                item = {
                    'name': name,
                    'href': href,
                    'type': 'directory' if href.endswith('/') else 'file',
                }
                
                if len(cells) > 1:
                    modified_text = cells[1].get_text(strip=True)
                    if modified_text:
                        item['modified'] = modified_text
                
                if len(cells) > 2:
                    size_text = cells[2].get_text(strip=True)
                    if size_text and size_text != '-':
                        try:
                            item['size'] = int(size_text.replace(',', ''))
                        except ValueError:
                            pass
                
                items.append(item)
        
        return items
    
    # Parse pre tag format
    # Format: <a href="name/">name/</a>                         date      size
    # Links are followed by whitespace, date, whitespace, size
    links = pre.find_all('a')
    
    for link in links:
        href = link.get('href', '')
        name = link.get_text(strip=True)
        
        # Skip parent directory
        if name in ['../', 'Parent Directory', '..']:
            continue
        
        if not name:
            continue
        
        item = {
            'name': name,
            'href': href,
        }
        
        # Determine type (directory if href ends with /)
        if href.endswith('/'):
            item['type'] = 'directory'
        else:
            item['type'] = 'file'
        
        # Get text after the link (date and size)
        # The link is followed by whitespace, date, whitespace, size
        link_text = str(link)
        next_text = link.next_sibling
        
        if next_text:
            # Parse the text after the link
            # Format: "                        30-Nov-2022 18:01       -"
            parts = next_text.strip().split()
            if len(parts) >= 2:
                # First parts are date/time
                date_parts = parts[:2] if len(parts) >= 2 else [parts[0]]
                item['modified'] = ' '.join(date_parts)
                
                # Last part might be size
                if len(parts) > 2:
                    size_text = parts[-1]
                    if size_text != '-' and size_text:
                        try:
                            item['size'] = int(size_text.replace(',', ''))
                        except ValueError:
                            pass
        
        items.append(item)
    
    return items


def fetch_directory_listing(url: str) -> List[Dict]:
    """
    Fetch and parse Apache-style directory listing from URL.
    Returns list of items with name, type, size, modified date.
    """
    try:
        logger.debug(f"Fetching directory listing: {url}")
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        
        # Parse HTML
        items = parse_apache_directory_listing(response.text)
        
        logger.debug(f"Found {len(items)} items in {url}")
        return items
        
    except requests.RequestException as e:
        logger.warning(f"Error fetching directory listing {url}: {e}")
        return []
    except Exception as e:
        logger.warning(f"Error parsing directory listing {url}: {e}")
        return []


def fetch_file_metadata(file_url: str) -> Optional[Dict]:
    """
    Fetch file metadata via HTTP HEAD request.
    Returns dict with size and modified date, or None if failed.
    """
    try:
        logger.debug(f"Fetching file metadata: {file_url}")
        response = requests.head(file_url, timeout=REQUEST_TIMEOUT, allow_redirects=True)
        response.raise_for_status()
        
        metadata = {}
        
        # Get size from Content-Length header
        content_length = response.headers.get('Content-Length')
        if content_length:
            try:
                metadata['size'] = int(content_length)
            except ValueError:
                pass
        
        # Get modified date from Last-Modified header
        last_modified = response.headers.get('Last-Modified')
        if last_modified:
            try:
                # Parse RFC 2822 date format
                dt = datetime.strptime(last_modified, '%a, %d %b %Y %H:%M:%S %Z')
                metadata['modified'] = dt.isoformat()
            except ValueError:
                metadata['modified'] = last_modified
        
        return metadata
        
    except requests.RequestException as e:
        logger.debug(f"Error fetching file metadata {file_url}: {e}")
        return None
    except Exception as e:
        logger.debug(f"Error parsing file metadata {file_url}: {e}")
        return None


def discover_domains(base_url: str) -> List[str]:
    """
    Discover domain subdirectories from main directory listing.
    Returns list of domain names.
    """
    logger.info(f"Discovering domains from {base_url}")
    items = fetch_directory_listing(base_url)
    
    domains = []
    for item in items:
        if item.get('type') == 'directory':
            name = item.get('name', '').rstrip('/')
            if name:
                domains.append(name)
    
    logger.info(f"Found {len(domains)} domains")
    return sorted(domains)


def discover_dates(domain_url: str) -> List[str]:
    """
    Discover date subdirectories (YYYY-MM-DD format) from domain directory.
    Returns list of date strings in YYYY-MM-DD format.
    """
    logger.debug(f"Discovering dates from {domain_url}")
    items = fetch_directory_listing(domain_url)
    
    dates = []
    # Match YYYY-MM-DD format
    date_pattern = re.compile(r'^\d{4}-\d{2}-\d{2}$')
    
    for item in items:
        if item.get('type') == 'directory':
            name = item.get('name', '').rstrip('/')
            if date_pattern.match(name):
                dates.append(name)
    
    logger.debug(f"Found {len(dates)} date directories")
    return sorted(dates)


def discover_files(date_url: str) -> List[Dict]:
    """
    Discover files from date directory and fetch their metadata.
    Returns list of file metadata dicts.
    """
    logger.debug(f"Discovering files from {date_url}")
    items = fetch_directory_listing(date_url)
    
    files = []
    for item in items:
        if item.get('type') == 'file':
            name = item.get('name', '')
            if not name:
                continue
            
            # Build file URL
            file_url = urljoin(date_url, name)
            
            # Get metadata from directory listing first
            file_data = {
                'name': name,
                'url': file_url,
                'size': item.get('size', 0) or 0,
            }
            
            if item.get('modified'):
                file_data['modified'] = item.get('modified')
            
            # Try to get more accurate metadata via HEAD request
            time.sleep(REQUEST_DELAY)
            head_metadata = fetch_file_metadata(file_url)
            if head_metadata:
                if 'size' in head_metadata:
                    file_data['size'] = head_metadata['size']
                if 'modified' in head_metadata:
                    file_data['modified'] = head_metadata['modified']
            
            files.append(file_data)
    
    logger.debug(f"Found {len(files)} files")
    return files


def domain_to_slug(domain: str) -> str:
    """Convert domain to filesystem-safe slug."""
    if not domain:
        return 'unknown'
    # Replace dots with hyphens
    slug = domain.lower().replace('.', '-')
    # Remove special characters
    slug = ''.join(c for c in slug if c.isalnum() or c == '-')
    return slug


def date_to_ISO(date_str: str) -> str:
    """Convert date string to ISO format YYYY-MM-DD.
    Handles both YYYY-MM-DD and YYYYMMDD formats.
    """
    # If already in YYYY-MM-DD format, return as is
    if re.match(r'^\d{4}-\d{2}-\d{2}$', date_str):
        return date_str
    
    # Try YYYYMMDD format
    try:
        dt = datetime.strptime(date_str, '%Y%m%d')
        return dt.strftime('%Y-%m-%d')
    except ValueError:
        return date_str


def date_to_YYYYMMDD(date_str: str) -> str:
    """Convert date string to YYYYMMDD format.
    Handles both YYYY-MM-DD and YYYYMMDD formats.
    """
    # If already in YYYYMMDD format, return as is
    if re.match(r'^\d{8}$', date_str):
        return date_str
    
    # Try YYYY-MM-DD format
    try:
        dt = datetime.strptime(date_str, '%Y-%m-%d')
        return dt.strftime('%Y%m%d')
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


def process_dataportals_web(base_url: str) -> Dict[Tuple[str, str], List[Dict]]:
    """
    Main processing function to discover all domains, dates, and files.
    Returns: {(domain, date_YYYYMMDD): [file_info, ...]}
    """
    logger.info("Starting dataportals web processing...")
    
    # Discover domains
    domains = discover_domains(base_url)
    
    if not domains:
        logger.warning("No domains found")
        return {}
    
    grouped = defaultdict(list)
    total_processed = 0
    total_skipped = 0
    
    # Process each domain
    for domain in domains:
        domain_url = urljoin(base_url, domain + '/')
        logger.info(f"Processing domain: {domain}")
        
        time.sleep(REQUEST_DELAY)
        
        # Discover dates for this domain
        dates = discover_dates(domain_url)
        
        if not dates:
            logger.debug(f"No date directories found for {domain}")
            total_skipped += 1
            continue
        
        # Process each date
        for date_str in dates:
            date_url = urljoin(domain_url, date_str + '/')
            logger.info(f"Processing {domain}/{date_str}")
            
            time.sleep(REQUEST_DELAY)
            
            # Discover files for this date
            files = discover_files(date_url)
            
            if not files:
                logger.debug(f"No files found for {domain}/{date_str}")
                continue
            
            # Add resource metadata to files
            for file_data in files:
                filename = file_data.get('name', '')
                file_data['type'] = get_resource_type(filename)
                extension = get_file_extension(filename)
                if extension:
                    file_data['extension'] = extension
            
            grouped[(domain, date_str)].extend(files)
            total_processed += 1
    
    logger.info(f"Processed {total_processed} domain+date combinations (skipped {total_skipped} domains)")
    logger.info(f"Grouped into {len(grouped)} domain+date combinations")
    
    return dict(grouped)


def generate_record_yaml(domain: str, date_str: str, files: List[Dict], 
                         collection_info: Dict, output_dir: Path) -> Path:
    """Generate YAML file for a record."""
    # Convert date to YYYYMMDD for record ID
    date_compact = date_to_YYYYMMDD(date_str)
    domain_slug = domain_to_slug(domain)
    record_id = f"{domain_slug}-{date_compact}"
    
    # Generate name: domain (YYYY-MM-DD)
    date_iso = date_to_ISO(date_str)
    name = f"{domain} ({date_iso})"
    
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
    output_dir = project_root / 'data' / 'records'
    
    # Load collection info
    collection_info = load_collection_info(project_root)
    
    # Process web directory
    logger.info("Step 1: Processing web directory...")
    grouped_files = process_dataportals_web(BASE_URL)
    
    if not grouped_files:
        logger.warning("No files to process")
        sys.exit(0)
    
    # Generate YAML files
    logger.info("Step 2: Generating YAML files...")
    records = []
    total_records = 0
    
    for (domain, date_str), files in sorted(grouped_files.items()):
        try:
            output_file = generate_record_yaml(domain, date_str, files, collection_info, output_dir)
            total_records += 1
            
            # Build record entry for collection
            date_iso = date_to_ISO(date_str)
            date_compact = date_to_YYYYMMDD(date_str)
            record_entry = {
                'id': f"{domain_to_slug(domain)}-{date_compact}",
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
    logger.info("Step 3: Updating collection metadata...")
    if update_collection(project_root, records, output_dir):
        logger.info("Collection updated successfully")
    else:
        logger.warning("Failed to update collection")
    
    logger.info(f"\n✓ Complete! Generated {total_records} record files")
    logger.info(f"  Output directory: {output_dir / 'dataportals'}")


if __name__ == '__main__':
    main()

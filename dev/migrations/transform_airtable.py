#!/usr/bin/env python3
"""
Transform Airtable JSON data to normalized structure with resolved references.
"""

import json
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional
from urllib.parse import urlparse


def load_json_file(file_path: Path) -> List[Dict]:
    """Load JSON file and return list of records."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def create_lookup_table(records: List[Dict], key_field: str = 'id') -> Dict[str, Dict]:
    """Create a lookup dictionary from records."""
    lookup = {}
    for record in records:
        record_id = record.get(key_field)
        if record_id:
            lookup[record_id] = record
    return lookup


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


def resolve_reference(ref_id: str, lookup: Dict[str, Dict], name_field: str = 'name') -> Optional[Dict]:
    """Resolve a reference ID to the actual record."""
    if not ref_id:
        return None
    record = lookup.get(ref_id)
    if not record:
        return None
    
    # Extract fields from record
    fields = record.get('fields', {})
    result = {
        'id': ref_id,
        'name': fields.get(name_field) or fields.get('name', ''),
    }
    
    # Add createdTime if available
    if 'createdTime' in record:
        result['created'] = record['createdTime']
    
    return result


def resolve_reference_list(ref_ids: List[str], lookup: Dict[str, Dict], name_field: str = 'name') -> List[Dict]:
    """Resolve a list of reference IDs."""
    if not ref_ids:
        return []
    return [r for r in [resolve_reference(ref_id, lookup, name_field) for ref_id in ref_ids] if r]


def normalize_plan(plan: Dict, lookups: Dict[str, Dict[str, Dict]]) -> Dict[str, Any]:
    """Normalize a plan record with all references resolved."""
    fields = plan.get('fields', {})
    plan_id = plan.get('id')
    
    # Resolve all references
    status = resolve_reference_list(fields.get('status', []), lookups['status'])
    resource_type = resolve_reference_list(fields.get('resource_type', []), lookups['resource_type'])
    reason = resolve_reference_list(fields.get('reason', []), lookups['reason'])
    format_refs = resolve_reference_list(fields.get('format', []), lookups['format'])
    collection = resolve_reference_list(fields.get('collection', []), lookups['collection'])
    source = resolve_reference_list(fields.get('Source', []), lookups['source'])
    
    # Build normalized record
    normalized = {
        'id': plan_id,
        'name': fields.get('name', ''),
        'url': fields.get('url', ''),
        'created': plan.get('createdTime', ''),
    }
    
    # Add domain for matching files
    if normalized['url']:
        normalized['domain'] = extract_domain(normalized['url'])
    
    # Add resolved references
    if status:
        normalized['status'] = status[0]['name']
        normalized['status_id'] = status[0]['id']
    
    if resource_type:
        normalized['resource_type'] = resource_type[0]['name']
        normalized['resource_type_id'] = resource_type[0]['id']
    
    if reason:
        normalized['reason'] = reason[0]['name']
        normalized['reason_id'] = reason[0]['id']
        # Check for reason_url in fields
        if 'reason_url' in fields:
            normalized['reason_url'] = fields['reason_url']
    
    if format_refs:
        normalized['format'] = format_refs[0]['name']
        normalized['format_id'] = format_refs[0]['id']
    
    if collection:
        normalized['collection'] = {
            'id': collection[0]['id'],
            'name': collection[0]['name'],
        }
        # Try to get slug from collection lookup
        coll_record = lookups['collection'].get(collection[0]['id'])
        if coll_record and 'fields' in coll_record:
            coll_fields = coll_record['fields']
            if 'slug' in coll_fields:
                normalized['collection']['slug'] = coll_fields['slug']
    
    if source:
        normalized['source'] = {
            'id': source[0]['id'],
            'name': source[0]['name'],
        }
    
    # Add optional fields
    if 'strategy' in fields:
        normalized['strategy'] = fields['strategy']
    
    if 'tools' in fields:
        tools = fields['tools']
        if isinstance(tools, list):
            normalized['tools'] = tools
        elif isinstance(tools, str):
            normalized['tools'] = [tools]
    
    if 'date' in fields:
        normalized['date'] = fields['date']
    
    if 'priority' in fields:
        normalized['priority'] = fields['priority']
    
    if 'storage_url' in fields:
        normalized['storage_url'] = fields['storage_url']
    
    if 'cloud_url' in fields:
        normalized['cloud_url'] = fields['cloud_url']
    
    return normalized


def normalize_collection(collection: Dict, lookups: Dict[str, Dict[str, Dict]]) -> Dict[str, Any]:
    """Normalize a collection record."""
    fields = collection.get('fields', {})
    collection_id = collection.get('id')
    
    normalized = {
        'id': collection_id,
        'name': fields.get('name', ''),
        'created': collection.get('createdTime', ''),
    }
    
    # Add slug
    if 'slug' in fields:
        normalized['slug'] = fields['slug']
    
    # Add optional fields
    if 'description' in fields:
        normalized['description'] = fields['description']
    
    if 'collection_type' in fields:
        normalized['collection_type'] = fields['collection_type']
    
    if 'c_date' in fields:
        normalized['collection_date'] = fields['c_date']
    
    if 'reason' in fields:
        normalized['reason'] = fields['reason']
    
    if 'reason_url' in fields:
        normalized['reason_url'] = fields['reason_url']
    
    # Add plans list (will be populated later)
    if 'plans' in fields:
        normalized['plan_ids'] = fields['plans']
        normalized['num_records'] = len(fields['plans'])
    elif 'num_records' in fields:
        normalized['num_records'] = fields['num_records']
    
    return normalized


def main():
    """Main transformation function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    airtable_dir = project_root / 'data' / 'airtable'
    
    print("Loading Airtable data...")
    
    # Load all lookup tables
    lookups = {
        'status': create_lookup_table(load_json_file(airtable_dir / 'status.json')),
        'source': create_lookup_table(load_json_file(airtable_dir / 'source.json')),
        'resource_type': create_lookup_table(load_json_file(airtable_dir / 'resource_type.json')),
        'format': create_lookup_table(load_json_file(airtable_dir / 'format.json')),
        'reason': create_lookup_table(load_json_file(airtable_dir / 'reason.json')),
        'collection': create_lookup_table(load_json_file(airtable_dir / 'collection.json')),
    }
    
    # Load plans and collections
    print("Loading plans...")
    plans_raw = load_json_file(airtable_dir / 'plans.json')
    print(f"Loaded {len(plans_raw)} plans")
    
    print("Loading collections...")
    collections_raw = load_json_file(airtable_dir / 'collection.json')
    print(f"Loaded {len(collections_raw)} collections")
    
    # Normalize plans
    print("Normalizing plans...")
    plans_normalized = {}
    for plan in plans_raw:
        normalized = normalize_plan(plan, lookups)
        plans_normalized[normalized['id']] = normalized
    
    # Normalize collections
    print("Normalizing collections...")
    collections_normalized = {}
    for collection in collections_raw:
        normalized = normalize_collection(collection, lookups)
        collections_normalized[normalized['id']] = normalized
    
    # Save normalized data
    output_dir = project_root / 'data' / 'normalized'
    output_dir.mkdir(exist_ok=True)
    
    print(f"Saving normalized data to {output_dir}...")
    
    with open(output_dir / 'plans.json', 'w', encoding='utf-8') as f:
        json.dump(list(plans_normalized.values()), f, ensure_ascii=False, indent=2)
    
    with open(output_dir / 'collections.json', 'w', encoding='utf-8') as f:
        json.dump(list(collections_normalized.values()), f, ensure_ascii=False, indent=2)
    
    # Save lookups for reference
    with open(output_dir / 'lookups.json', 'w', encoding='utf-8') as f:
        # Only save IDs and names for lookups
        lookups_simple = {}
        for key, lookup in lookups.items():
            lookups_simple[key] = {
                k: {
                    'id': v.get('id'),
                    'name': v.get('fields', {}).get('name', ''),
                }
                for k, v in lookup.items()
            }
        json.dump(lookups_simple, f, ensure_ascii=False, indent=2)
    
    print(f"✓ Normalized {len(plans_normalized)} plans")
    print(f"✓ Normalized {len(collections_normalized)} collections")
    print(f"✓ Saved to {output_dir}")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
Translate metadata IDs from Russian to English and update all references.
"""

import yaml
import json
import re
import shutil
from pathlib import Path
from typing import Dict, List, Set, Any


def transliterate_russian(text: str) -> str:
    """Transliterate Russian text to Latin."""
    translit_map = {
        'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd',
        'е': 'e', 'ё': 'yo', 'ж': 'zh', 'з': 'z', 'и': 'i',
        'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n',
        'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't',
        'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch',
        'ш': 'sh', 'щ': 'sch', 'ъ': '', 'ы': 'y', 'ь': '',
        'э': 'e', 'ю': 'yu', 'я': 'ya',
        'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D',
        'Е': 'E', 'Ё': 'Yo', 'Ж': 'Zh', 'З': 'Z', 'И': 'I',
        'Й': 'Y', 'К': 'K', 'Л': 'L', 'М': 'M', 'Н': 'N',
        'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T',
        'У': 'U', 'Ф': 'F', 'Х': 'H', 'Ц': 'Ts', 'Ч': 'Ch',
        'Ш': 'Sh', 'Щ': 'Sch', 'Ъ': '', 'Ы': 'Y', 'Ь': '',
        'Э': 'E', 'Ю': 'Yu', 'Я': 'Ya'
    }
    result = ''.join(translit_map.get(c, c) for c in text)
    return result.lower().replace(' ', '-').replace('_', '-')


def generate_slug(text: str) -> str:
    """Generate slug from text."""
    # Remove special chars, keep alphanumeric and hyphens
    slug = re.sub(r'[^\w\s-]', '', text)
    slug = re.sub(r'[-\s]+', '-', slug)
    slug = slug.strip('-').lower()
    return slug


# Status translations
STATUS_TRANSLATIONS = {
    'status-запланирован': 'status-planned',
    'status-не-собран': 'status-not-collected',
    'status-невозможно-собрать': 'status-impossible',
    'status-ожидает-загрузки-в-хранилище': 'status-awaiting-storage',
    'status-собирается': 'status-collecting',
    'status-собран': 'status-collected',
}

# Resource type translations
RESOURCE_TYPE_TRANSLATIONS = {
    'resource-type-аккаунт-в-социальной-сети': 'resource-type-social-account',
    'resource-type-блог': 'resource-type-blog',
    'resource-type-видеоархив': 'resource-type-video-archive',
    'resource-type-личный-сайт': 'resource-type-personal-site',
    'resource-type-официальный-сайт-организации': 'resource-type-official-site',
    'resource-type-публичная-страница-вконтакте': 'resource-type-vk-page',
    'resource-type-раздел-сайта': 'resource-type-site-section',
    'resource-type-сайт': 'resource-type-site',
    'resource-type-сайт-портфолио': 'resource-type-portfolio',
    'resource-type-сайт-проекта': 'resource-type-project-site',
    'resource-type-страница-fb': 'resource-type-fb-page',
    'resource-type-телеграм-канал': 'resource-type-telegram',
}

# Source translations (transliterate Russian, keep English)
SOURCE_TRANSLATIONS = {
    'source-garage-museum': 'source-garage-museum',
    'source-sygma': 'source-sygma',
    'source-иван-засурский': 'source-ivan-zasursky',
    'source-инфокультура': 'source-infokultura',
    'source-международный-мемориал': 'source-international-memorial',
    'source-роснано': 'source-rosnano',
    'source-сообщество': 'source-community',
}

# Reason translations - common patterns
REASON_PATTERNS = {
    # Blocking reasons
    'блокировка': 'blocking',
    'роскомнадзор': 'roskomnadzor',
    'роскомнадзором': 'roskomnadzor',
    'небезопасность': 'unsafe',
    'платформы': 'platform',
    
    # Preservation reasons
    'сохранение': 'preservation',
    'культурного': 'cultural',
    'наследия': 'heritage',
    'культурного-наследия': 'cultural-heritage',
    
    # Closure reasons
    'закрытия': 'closure',
    'закрытие': 'closure',
    'сайта': 'site',
    'автором': 'author',
    'анонс': 'announcement',
    
    # Request reasons
    'внешний': 'external',
    'запрос': 'request',
    'внешний-запрос': 'external-request',
    
    # Other common terms
    'высокая': 'high',
    'вероятность': 'risk',
    'высокая-вероятность': 'high-risk',
    'требование': 'requirement',
    'ликвидировать': 'liquidation',
    'генпрокуратуры': 'prosecutor',
    'предбанкротное': 'pre-bankruptcy',
    'состояние': 'state',
    'организации': 'organization',
    'смерть': 'death',
    'владельца': 'owner',
    'ресурса': 'resource',
    'уничтожение': 'destruction',
    'удаления': 'deletion',
    'телеграм': 'telegram',
    'канала': 'channel',
    'редакцией': 'editorial',
    'недоступность': 'unavailable',
    'временная': 'temporary',
    'недоступность': 'unavailability',
    'проекта': 'project',
    'конфликта': 'conflict',
    'собственника': 'owner',
    'редакции': 'editorial',
    'приостановка': 'suspension',
    'прекращение': 'termination',
    'деятельности': 'activity',
    'обновлялся': 'not-updated',
    'несколько': 'several',
    'лет': 'years',
    'риск': 'risk',
    'пропасть': 'disappear',
    'ближайшем': 'near',
    'будущем': 'future',
    'слухи': 'rumors',
    'потенциальном': 'potential',
    'закрытии': 'closure',
    'ноябре': 'november',
    'внесение': 'designation',
    'реестр': 'registry',
    'иностранных': 'foreign',
    'агентов': 'agents',
    'иноагентов': 'foreign-agents',
    'нежелательных': 'undesirable',
    'организаций': 'organizations',
    'запрет': 'ban',
    'instagram': 'instagram',
    'россии': 'russia',
    'после': 'after',
    'признания': 'recognition',
    'meta': 'meta',
    'экстремистской': 'extremist',
    'организацией': 'organization',
}


def translate_reason_id(old_id: str, name: str, used_ids: Set[str]) -> str:
    """Translate reason ID to shorter English version."""
    # Remove prefix
    if old_id.startswith('reason-'):
        text = old_id[7:]  # Remove 'reason-' prefix
    else:
        text = old_id
    
    # Try direct pattern matching first
    text_lower = text.lower()
    
    # Common specific translations - collect all matches, use most specific
    base_id = None
    
    # Most specific matches first
    if 'блокировка-роскомнадзора' in text_lower or 'блокировка-роскомнадзором' in text_lower:
        base_id = 'reason-roskomnadzor-blocking'
    elif 'сохранение-культурного-наследия' in text_lower:
        base_id = 'reason-cultural-heritage'
    elif 'требование-генпрокуратуры' in text_lower and 'ликвидировать' in text_lower:
        base_id = 'reason-prosecutor-liquidation'
    elif 'предбанкротное-состояние' in text_lower:
        base_id = 'reason-pre-bankruptcy'
    elif 'высокая-вероятность-блокировки' in text_lower:
        base_id = 'reason-high-blocking-risk'
    elif 'анонс-закрытия-сайта' in text_lower:
        if 'автором' in text_lower:
            base_id = 'reason-author-closure'
        elif 'с-1-апреля' in text_lower:
            base_id = 'reason-site-closure-april-2022'
        elif 'с-16-марта' in text_lower:
            base_id = 'reason-site-closure-march-2022'
        else:
            base_id = 'reason-site-closure'
    elif 'анонс-удаления-телеграм' in text_lower:
        base_id = 'reason-telegram-deletion'
    elif 'блокировка-небезопасность-платформы' in text_lower:
        base_id = 'reason-platform-unsafe'
    elif 'блокировка-издания-в-россии' in text_lower:
        base_id = 'reason-publication-blocking'
    elif 'смерть-единственного-владельца' in text_lower:
        base_id = 'reason-owner-death'
    elif 'временная-недоступность' in text_lower:
        base_id = 'reason-temporary-unavailable'
    elif 'недоступность-проекта' in text_lower:
        base_id = 'reason-project-unavailable'
    elif 'внесение-организации-в-реестр-иностранных-агентов' in text_lower:
        base_id = 'reason-foreign-agent-designation'
    elif 'запрет-instagram-в-россии' in text_lower:
        base_id = 'reason-instagram-ban'
    elif 'внесение-организации-в-список-нежелательных-организаций' in text_lower:
        base_id = 'reason-undesirable-organization'
    elif 'внесение-редакторов-и-журналистов-проекта-в-реестр-иноагентов' in text_lower:
        base_id = 'reason-journalists-foreign-agents'
    elif 'сайт-не-обновлялся' in text_lower or 'не-обновлялся' in text_lower:
        base_id = 'reason-not-updated'
    elif 'высокая-вероятность-последующих-ограничений' in text_lower:
        base_id = 'reason-high-restriction-risk'
    elif 'вероятна-приостановка-или-прекращение-деятельности' in text_lower:
        base_id = 'reason-activity-suspension-risk'
    elif 'высокая-вероятность-закрытия' in text_lower:
        base_id = 'reason-high-closure-risk'
    elif 'высокая-вероятность-ликвидации' in text_lower:
        base_id = 'reason-high-liquidation-risk'
    elif 'внешний-запрос' in text_lower:
        # Extract key term from name
        name_lower = name.lower()
        if 'авторский-сайт' in name_lower or 'авторский сайт' in name_lower:
            base_id = 'reason-author-site-request'
        elif 'архив' in name_lower:
            base_id = 'reason-archive-request'
        elif 'онлайн-выставка' in name_lower or 'выставка' in name_lower:
            base_id = 'reason-exhibition-request'
        else:
            base_id = 'reason-external-request'
    elif 'сохранение-архивов' in text_lower:
        base_id = 'reason-archive-preservation'
    elif 'сохранение-цифрового-искусства' in text_lower:
        base_id = 'reason-digital-art-preservation'
    elif 'сохранение-контента' in text_lower:
        base_id = 'reason-content-preservation'
    elif 'уничтожение-закрытие-сайта' in text_lower:
        base_id = 'reason-site-destruction'
    elif 'слухи-о-потенциальном-закрытии' in text_lower:
        base_id = 'reason-closure-rumors'
    elif 'временное-закрытие-сайта' in text_lower:
        base_id = 'reason-temporary-closure'
    elif 'сайт-остановил-работу' in text_lower:
        base_id = 'reason-site-stopped'
    
    # Generic fallback: transliterate and shorten
    # Remove common words and transliterate
    words = text.split('-')
    key_words = []
    for word in words:
        if word and len(word) > 2:  # Skip very short words
            transliterated = transliterate_russian(word)
            if transliterated and transliterated not in ['i', 'v', 'a', 's', 'na', 'po', 'za']:
                key_words.append(transliterated)
    
    # Determine base result
    if base_id:
        result = base_id
    elif key_words:
        # Take first 3-4 key words max
        result = 'reason-' + '-'.join(key_words[:4])
        # Limit total length
        if len(result) > 60:
            result = result[:60].rstrip('-')
    else:
        # Last resort: transliterate entire text
        transliterated = transliterate_russian(text)
        result = 'reason-' + transliterated
        if len(result) > 60:
            result = result[:60].rstrip('-')
    
    # Handle collisions - ensure unique ID
    original_result = result
    counter = 1
    while result in used_ids:
        result = f"{original_result}-{counter}"
        counter += 1
    
    used_ids.add(result)
    return result


def load_yaml_file(file_path: Path) -> Dict:
    """Load YAML file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def save_yaml_file(file_path: Path, data: Dict) -> None:
    """Save YAML file."""
    with open(file_path, 'w', encoding='utf-8') as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)


def build_metadata_mappings(project_root: Path) -> Dict[str, Dict[str, str]]:
    """Build ID mappings for metadata translation."""
    mappings = {
        'status': {},
        'resource_types': {},
        'sources': {},
        'reasons': {},
        'formats': {},  # Keep formats as-is but verify
    }
    
    metadata_dir = project_root / 'data' / 'metadata'
    
    # Process status
    status_file = metadata_dir / 'status.yaml'
    if status_file.exists():
        status_data = load_yaml_file(status_file)
        for item in status_data.get('items', []):
            old_id = item.get('id')
            if old_id and old_id in STATUS_TRANSLATIONS:
                mappings['status'][old_id] = STATUS_TRANSLATIONS[old_id]
    
    # Process resource types
    rt_file = metadata_dir / 'resource_types.yaml'
    if rt_file.exists():
        rt_data = load_yaml_file(rt_file)
        for item in rt_data.get('items', []):
            old_id = item.get('id')
            if old_id and old_id in RESOURCE_TYPE_TRANSLATIONS:
                mappings['resource_types'][old_id] = RESOURCE_TYPE_TRANSLATIONS[old_id]
    
    # Process sources
    sources_file = metadata_dir / 'sources.yaml'
    if sources_file.exists():
        sources_data = load_yaml_file(sources_file)
        for item in sources_data.get('items', []):
            old_id = item.get('id')
            if old_id:
                if old_id in SOURCE_TRANSLATIONS:
                    mappings['sources'][old_id] = SOURCE_TRANSLATIONS[old_id]
                else:
                    # Handle any new sources by transliterating
                    if old_id.startswith('source-'):
                        text = old_id[7:]
                        if any(ord(c) > 127 for c in text):  # Has non-ASCII (Russian)
                            transliterated = transliterate_russian(text)
                            mappings['sources'][old_id] = f'source-{transliterated}'
                        else:
                            mappings['sources'][old_id] = old_id  # Already English
    
    # Process reasons
    reasons_file = metadata_dir / 'reasons.yaml'
    used_reason_ids = set()
    if reasons_file.exists():
        reasons_data = load_yaml_file(reasons_file)
        for item in reasons_data.get('items', []):
            old_id = item.get('id')
            name = item.get('name', '')
            if old_id:
                new_id = translate_reason_id(old_id, name, used_reason_ids)
                mappings['reasons'][old_id] = new_id
    
    # Process formats (keep as-is, but verify)
    formats_file = metadata_dir / 'formats.yaml'
    if formats_file.exists():
        formats_data = load_yaml_file(formats_file)
        for item in formats_data.get('items', []):
            old_id = item.get('id')
            if old_id:
                mappings['formats'][old_id] = old_id  # Keep formats as-is
    
    return mappings


def update_metadata_files(project_root: Path, mappings: Dict[str, Dict[str, str]]) -> None:
    """Update metadata YAML files with English IDs."""
    metadata_dir = project_root / 'data' / 'metadata'
    
    # Update status
    status_file = metadata_dir / 'status.yaml'
    if status_file.exists():
        status_data = load_yaml_file(status_file)
        for item in status_data.get('items', []):
            old_id = item.get('id')
            if old_id and old_id in mappings['status']:
                item['id'] = mappings['status'][old_id]
        save_yaml_file(status_file, status_data)
        print(f"  Updated status.yaml")
    
    # Update resource types
    rt_file = metadata_dir / 'resource_types.yaml'
    if rt_file.exists():
        rt_data = load_yaml_file(rt_file)
        for item in rt_data.get('items', []):
            old_id = item.get('id')
            if old_id and old_id in mappings['resource_types']:
                item['id'] = mappings['resource_types'][old_id]
        save_yaml_file(rt_file, rt_data)
        print(f"  Updated resource_types.yaml")
    
    # Update sources
    sources_file = metadata_dir / 'sources.yaml'
    if sources_file.exists():
        sources_data = load_yaml_file(sources_file)
        for item in sources_data.get('items', []):
            old_id = item.get('id')
            if old_id and old_id in mappings['sources']:
                item['id'] = mappings['sources'][old_id]
        save_yaml_file(sources_file, sources_data)
        print(f"  Updated sources.yaml")
    
    # Update reasons - ensure unique IDs
    reasons_file = metadata_dir / 'reasons.yaml'
    if reasons_file.exists():
        reasons_data = load_yaml_file(reasons_file)
        used_ids = set()
        for item in reasons_data.get('items', []):
            old_id = item.get('id')
            if old_id and old_id in mappings['reasons']:
                new_id = mappings['reasons'][old_id]
                # Ensure uniqueness
                original_new_id = new_id
                counter = 1
                while new_id in used_ids:
                    new_id = f"{original_new_id}-{counter}"
                    counter += 1
                used_ids.add(new_id)
                item['id'] = new_id
        save_yaml_file(reasons_file, reasons_data)
        print(f"  Updated reasons.yaml ({len(mappings['reasons'])} items)")
    
    # Formats are already English, just verify
    formats_file = metadata_dir / 'formats.yaml'
    if formats_file.exists():
        print(f"  Formats already in English, verified")


def update_record_files(project_root: Path, mappings: Dict[str, Dict[str, str]]) -> None:
    """Update record YAML files with new English metadata IDs."""
    records_dir = project_root / 'data' / 'records'
    
    updated_count = 0
    for record_file in records_dir.rglob('*.yaml'):
        if record_file.name.endswith('_files.yaml'):
            continue
        
        record_data = load_yaml_file(record_file)
        updated = False
        
        # Update status_id
        if 'status_id' in record_data:
            old_status_id = record_data['status_id']
            if old_status_id in mappings['status']:
                record_data['status_id'] = mappings['status'][old_status_id]
                updated = True
        
        # Update resource_type_id
        if 'resource_type_id' in record_data:
            old_rt_id = record_data['resource_type_id']
            if old_rt_id in mappings['resource_types']:
                record_data['resource_type_id'] = mappings['resource_types'][old_rt_id]
                updated = True
        
        # Update reason_id
        if 'reason_id' in record_data:
            old_reason_id = record_data['reason_id']
            if old_reason_id in mappings['reasons']:
                record_data['reason_id'] = mappings['reasons'][old_reason_id]
                updated = True
        
        # Update source.id
        if 'source' in record_data and isinstance(record_data['source'], dict):
            if 'id' in record_data['source']:
                old_source_id = record_data['source']['id']
                if old_source_id in mappings['sources']:
                    record_data['source']['id'] = mappings['sources'][old_source_id]
                    updated = True
        
        # Format IDs are already English, no update needed
        
        if updated:
            save_yaml_file(record_file, record_data)
            updated_count += 1
    
    print(f"  Updated {updated_count} record files")


def main():
    """Main translation function."""
    project_root = Path(__file__).resolve().parent.parent.parent
    
    print("=" * 60)
    print("Metadata ID Translation: Russian -> English")
    print("=" * 60)
    
    # Create backup
    print("\n[Step 1] Creating backup...")
    backup_dir = project_root / 'data' / 'backup_before_translation'
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    
    data_dir = project_root / 'data'
    for subdir in ['collections', 'records', 'metadata']:
        source_dir = data_dir / subdir
        if source_dir.exists():
            backup_subdir = backup_dir / subdir
            backup_subdir.mkdir(parents=True, exist_ok=True)
            for yaml_file in source_dir.glob('*.yaml'):
                shutil.copy2(yaml_file, backup_subdir / yaml_file.name)
    
    print(f"  Backup created at {backup_dir}")
    
    # Build mappings
    print("\n[Step 2] Building translation mappings...")
    mappings = build_metadata_mappings(project_root)
    
    total_mappings = sum(len(m) for m in mappings.values())
    print(f"  Generated {total_mappings} ID mappings:")
    for entity_type, id_map in mappings.items():
        print(f"    {entity_type}: {len(id_map)} items")
    
    # Save mapping file
    mapping_file = project_root / 'data' / 'metadata_id_mapping.json'
    with open(mapping_file, 'w', encoding='utf-8') as f:
        json.dump(mappings, f, ensure_ascii=False, indent=2)
    print(f"  Saved mapping to {mapping_file}")
    
    # Update metadata files
    print("\n[Step 3] Updating metadata files...")
    update_metadata_files(project_root, mappings)
    
    # Update record files
    print("\n[Step 4] Updating record files...")
    update_record_files(project_root, mappings)
    
    print("\n" + "=" * 60)
    print("✓ Translation complete!")
    print("=" * 60)
    print(f"  Backup: {backup_dir}")
    print(f"  Mapping: {mapping_file}")
    print("\nNext steps:")
    print("  1. Run validation: python3 scripts/validate_yaml.py")
    print("  2. Review changes and test")
    print("  3. If issues, restore from backup")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
Local file collector script for Ruarxive database.
Runs directly on the server to collect file information from specified directories.
Use this script when you have direct filesystem access to the server.
"""

import os
import csv
import json
import sys
import logging
import time
import stat
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional
from collections import defaultdict

# Directory list - update this if needed
DIRECTORIES = [
    "OGDHub",
    "apibackuper",
    "armenia2024",
    "datacollect",
    "dataportals",
    "ftpmirrors",
    "mirrors",
    "mirrors2010",
    "webarchive",
    "webcollect",
    "webcollect2017",
    "webcollect2018",
    "webcollect2019",
    "webcollect2020",
    "webcollect2021",
    "webcollect2022",
    "webcollect2023",
    "webcollect2024",
    "webcollect2025",
    "webtimedcoll",
    "wikicollect",
]


class LocalFileCollector:
    def __init__(self, base_path: str, logger: Optional[logging.Logger] = None):
        self.base_path = Path(base_path)
        self.logger = logger or logging.getLogger(__name__)
        self.stats = {
            'files_processed': 0,
            'dirs_processed': 0,
            'errors': 0,
            'files_skipped': 0,
            'start_time': None,
            'last_progress_time': None
        }
    
    def collect_file_info(self, file_path: Path, source_directory: str) -> Optional[Dict]:
        """
        Collect information about a single file.
        Returns None if file cannot be accessed.
        """
        try:
            file_stat = file_path.stat()
            
            file_info = {
                'source_directory': source_directory,
                'path': str(file_path),
                'filename': file_path.name,
                'size': file_stat.st_size,
                'modified': datetime.fromtimestamp(file_stat.st_mtime).isoformat(),
                'permissions': oct(file_stat.st_mode)[-3:],
                'uid': file_stat.st_uid,
                'gid': file_stat.st_gid,
            }
            
            # Add additional info if available
            try:
                file_info['accessed'] = datetime.fromtimestamp(file_stat.st_atime).isoformat()
            except:
                pass
            
            try:
                file_info['created'] = datetime.fromtimestamp(file_stat.st_ctime).isoformat()
            except:
                pass
            
            return file_info
            
        except PermissionError as e:
            self.stats['errors'] += 1
            self.logger.warning(f"Permission denied for {file_path}: {e}")
            return {
                'source_directory': source_directory,
                'path': str(file_path),
                'filename': file_path.name,
                'size': None,
                'modified': None,
                'permissions': None,
                'uid': None,
                'gid': None,
                'error': 'Permission denied'
            }
        except FileNotFoundError:
            self.stats['files_skipped'] += 1
            self.logger.debug(f"File not found (may have been deleted): {file_path}")
            return None
        except Exception as e:
            self.stats['errors'] += 1
            self.logger.warning(f"Error getting file info for {file_path}: {e}")
            return {
                'source_directory': source_directory,
                'path': str(file_path),
                'filename': file_path.name,
                'size': None,
                'modified': None,
                'permissions': None,
                'uid': None,
                'gid': None,
                'error': str(e)
            }
    
    def list_files_recursive(self, directory_path: Path, source_directory: str) -> List[Dict]:
        """
        Recursively list all files in a directory and collect their information.
        Returns a list of dictionaries with file information.
        """
        files = []
        dir_count = 0
        file_count = 0
        
        def walk_directory(path: Path, depth: int = 0):
            nonlocal dir_count, file_count
            indent = "  " * depth
            
            try:
                if not path.exists():
                    self.logger.warning(f"{indent}Path does not exist: {path}")
                    return
                
                if not path.is_dir():
                    self.logger.warning(f"{indent}Path is not a directory: {path}")
                    return
                
                self.logger.debug(f"{indent}Scanning directory: {path}")
                list_start = time.time()
                
                try:
                    items = list(path.iterdir())
                except PermissionError as e:
                    self.logger.error(f"{indent}Permission denied accessing directory {path}: {e}")
                    self.stats['errors'] += 1
                    return
                
                list_time = time.time() - list_start
                
                if list_time > 1.0:
                    self.logger.debug(f"{indent}  Directory listing took {list_time:.2f}s ({len(items)} items)")
                
                dir_count += 1
                self.stats['dirs_processed'] += 1
                
                for idx, item in enumerate(items):
                    # Progress update every 100 items
                    if (idx + 1) % 100 == 0:
                        elapsed = time.time() - self.stats['start_time'] if self.stats['start_time'] else 0
                        self.logger.debug(f"{indent}  Processed {idx + 1}/{len(items)} items in {path} "
                                        f"(total: {self.stats['files_processed']} files, "
                                        f"{self.stats['dirs_processed']} dirs, "
                                        f"{elapsed:.1f}s elapsed)")
                    
                    try:
                        if item.is_dir():
                            # Skip symlinks that point to directories to avoid infinite loops
                            if item.is_symlink():
                                self.logger.debug(f"{indent}  Skipping symlink directory: {item}")
                            else:
                                # Recursively process subdirectories
                                walk_directory(item, depth + 1)
                        elif item.is_file():
                            # It's a file, collect information
                            file_count += 1
                            self.stats['files_processed'] += 1
                            
                            file_info = self.collect_file_info(item, source_directory)
                            if file_info:
                                files.append(file_info)
                                
                                # Log large files
                                if file_info.get('size', 0) > 100 * 1024 * 1024:  # > 100MB
                                    self.logger.debug(f"{indent}  Large file: {item.name} "
                                                     f"({file_info['size'] / (1024*1024):.1f} MB)")
                    except PermissionError as e:
                        self.logger.warning(f"{indent}  Permission denied for {item}: {e}")
                        self.stats['errors'] += 1
                    except Exception as e:
                        self.logger.warning(f"{indent}  Error processing {item}: {e}")
                        self.stats['errors'] += 1
                        
            except PermissionError as e:
                self.stats['errors'] += 1
                self.logger.error(f"{indent}Permission denied accessing directory {path}: {e}")
            except Exception as e:
                self.stats['errors'] += 1
                self.logger.error(f"{indent}Error listing directory {path}: {e}", exc_info=True)
        
        self.logger.info(f"Starting recursive file collection from {directory_path}")
        self.stats['start_time'] = time.time()
        walk_directory(directory_path)
        elapsed = time.time() - self.stats['start_time']
        
        self.logger.info(f"Completed scanning {directory_path}: "
                        f"{file_count} files, {dir_count} directories, "
                        f"{self.stats['errors']} errors in {elapsed:.2f}s")
        
        return files
    
    def collect_files_from_directories(self, directories: List[str]) -> List[Dict]:
        """
        Collect file information from multiple directories.
        
        Args:
            directories: List of directory names to process
        
        Returns:
            List of file information dictionaries
        """
        all_files = []
        total_dirs = len(directories)
        dir_stats = defaultdict(int)
        
        self.logger.info(f"Starting collection from {total_dirs} directories")
        self.logger.info(f"Base path: {self.base_path}")
        self.stats['start_time'] = time.time()
        
        # Verify base path exists
        if not self.base_path.exists():
            self.logger.error(f"Base path does not exist: {self.base_path}")
            raise FileNotFoundError(f"Base path does not exist: {self.base_path}")
        
        if not self.base_path.is_dir():
            self.logger.error(f"Base path is not a directory: {self.base_path}")
            raise NotADirectoryError(f"Base path is not a directory: {self.base_path}")
        
        for dir_idx, directory in enumerate(directories, 1):
            directory_path = self.base_path / directory
            dir_start_time = time.time()
            
            self.logger.info(f"[{dir_idx}/{total_dirs}] Processing directory: {directory_path}")
            
            if not directory_path.exists():
                self.logger.warning(f"  ✗ Directory {directory_path} not found, skipping")
                dir_stats[directory] = 0
                continue
            
            if not directory_path.is_dir():
                self.logger.warning(f"  ✗ {directory_path} exists but is not a directory, skipping")
                dir_stats[directory] = 0
                continue
            
            try:
                self.logger.debug(f"Directory exists and is accessible")
                files = self.list_files_recursive(directory_path, directory)
                
                dir_elapsed = time.time() - dir_start_time
                self.logger.info(f"  ✓ Found {len(files)} files in {directory} (took {dir_elapsed:.2f}s)")
                
                all_files.extend(files)
                dir_stats[directory] = len(files)
                
                # Progress summary
                if dir_idx % 5 == 0 or dir_idx == total_dirs:
                    elapsed = time.time() - self.stats['start_time']
                    avg_time = elapsed / dir_idx
                    remaining = total_dirs - dir_idx
                    eta = avg_time * remaining
                    self.logger.info(f"Progress: {dir_idx}/{total_dirs} directories, "
                                    f"{len(all_files)} total files, "
                                    f"ETA: {eta/60:.1f} minutes")
                    
            except PermissionError as e:
                self.logger.error(f"  ✗ Permission denied accessing {directory_path}: {e}")
                dir_stats[directory] = 0
                self.stats['errors'] += 1
            except Exception as e:
                self.logger.error(f"  ✗ Error processing {directory_path}: {e}", exc_info=True)
                dir_stats[directory] = 0
                self.stats['errors'] += 1
        
        total_elapsed = time.time() - self.stats['start_time']
        
        # Print summary statistics
        self.logger.info("=" * 60)
        self.logger.info("Collection Summary:")
        self.logger.info(f"  Total directories processed: {total_dirs}")
        self.logger.info(f"  Total files collected: {len(all_files)}")
        self.logger.info(f"  Total errors: {self.stats['errors']}")
        self.logger.info(f"  Total time: {total_elapsed:.2f}s ({total_elapsed/60:.1f} minutes)")
        if len(all_files) > 0:
            self.logger.info(f"  Average files per directory: {len(all_files)/total_dirs:.1f}")
            self.logger.info(f"  Processing rate: {len(all_files)/total_elapsed:.1f} files/second")
        
        # Directory breakdown
        self.logger.debug("Directory breakdown:")
        for directory, count in sorted(dir_stats.items(), key=lambda x: x[1], reverse=True):
            self.logger.debug(f"  {directory}: {count} files")
        self.logger.info("=" * 60)
        
        return all_files


def save_as_jsonl(files: List[Dict], output_path: str, logger: Optional[logging.Logger] = None):
    """Save file information as JSONL (JSON Lines) format."""
    logger = logger or logging.getLogger(__name__)
    logger.info(f"Saving {len(files)} records to JSONL: {output_path}")
    
    save_start = time.time()
    file_size = 0
    
    try:
        with open(output_path, 'w', encoding='utf-8') as f:
            for idx, file_info in enumerate(files, 1):
                line = json.dumps(file_info, ensure_ascii=False) + '\n'
                f.write(line)
                file_size += len(line.encode('utf-8'))
                
                # Progress update for large files
                if idx % 10000 == 0:
                    logger.debug(f"  Written {idx}/{len(files)} records ({file_size / (1024*1024):.1f} MB)")
        
        save_time = time.time() - save_start
        file_size_mb = file_size / (1024 * 1024)
        logger.info(f"✓ Saved {len(files)} records to {output_path} "
                   f"({file_size_mb:.2f} MB in {save_time:.2f}s)")
    except Exception as e:
        logger.error(f"Error saving JSONL file: {e}", exc_info=True)
        raise


def save_as_csv(files: List[Dict], output_path: str, logger: Optional[logging.Logger] = None):
    """Save file information as CSV format."""
    logger = logger or logging.getLogger(__name__)
    
    if not files:
        logger.warning("No files to save to CSV")
        return
    
    logger.info(f"Saving {len(files)} records to CSV: {output_path}")
    
    fieldnames = ['source_directory', 'path', 'filename', 'size', 'modified', 
                  'permissions', 'uid', 'gid']
    
    # Add any additional fields that might be present (like 'error', 'accessed', 'created')
    all_fieldnames = set(fieldnames)
    for file_info in files[:100]:  # Check first 100 files for additional fields
        all_fieldnames.update(file_info.keys())
    fieldnames = fieldnames + [f for f in sorted(all_fieldnames) if f not in fieldnames]
    
    save_start = time.time()
    
    try:
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            
            for idx, file_info in enumerate(files, 1):
                writer.writerow(file_info)
                
                # Progress update for large files
                if idx % 10000 == 0:
                    logger.debug(f"  Written {idx}/{len(files)} records")
        
        save_time = time.time() - save_start
        file_size = os.path.getsize(output_path) / (1024 * 1024)
        logger.info(f"✓ Saved {len(files)} records to {output_path} "
                   f"({file_size:.2f} MB in {save_time:.2f}s)")
    except Exception as e:
        logger.error(f"Error saving CSV file: {e}", exc_info=True)
        raise


def load_directory_list_from_file(file_path: str, logger: Optional[logging.Logger] = None) -> List[str]:
    """Load directory list from file if it exists, otherwise use embedded list."""
    logger = logger or logging.getLogger(__name__)
    
    if os.path.exists(file_path):
        logger.info(f"Loading directory list from file: {file_path}")
        directories = []
        with open(file_path, 'r', encoding='utf-8') as f:
            for line_num, line in enumerate(f, 1):
                directory = line.strip()
                if directory and not directory.startswith('#'):
                    directories.append(directory)
                    logger.debug(f"  Added directory: {directory}")
        logger.info(f"Loaded {len(directories)} directories from {file_path}")
        return directories
    else:
        logger.info(f"Directory list file not found: {file_path}, using embedded list")
        return DIRECTORIES.copy()


def setup_logging(verbose: bool = False, log_file: Optional[str] = None):
    """Setup logging configuration."""
    log_level = logging.DEBUG if verbose else logging.INFO
    
    # Create formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Setup root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    # Clear existing handlers
    root_logger.handlers = []
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # File handler if specified
    if log_file:
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(logging.DEBUG)  # Always DEBUG for file
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
        logging.info(f"Logging to file: {log_file}")
    
    return root_logger


def main():
    import argparse
    
    # Parse command line arguments
    parser = argparse.ArgumentParser(
        description='Collect file information from local filesystem',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('-v', '--verbose', action='store_true',
                       help='Enable verbose/debug logging')
    parser.add_argument('--log-file', type=str, default=None,
                       help='Save detailed logs to file')
    parser.add_argument('--base-path', type=str, default='/pool2/archive/public',
                       help='Base path to scan (default: /pool2/archive/public)')
    parser.add_argument('--dirlist', type=str, default='dirlist.txt',
                       help='Path to directory list file (default: dirlist.txt in current directory)')
    parser.add_argument('--output-dir', type=str, default='.',
                       help='Output directory for results (default: current directory)')
    args = parser.parse_args()
    
    # Setup logging
    logger = setup_logging(verbose=args.verbose, log_file=args.log_file)
    
    # Configuration
    BASE_PATH = args.base_path
    DIRLIST_FILE = args.dirlist
    OUTPUT_DIR = Path(args.output_dir)
    
    logger.info("=" * 60)
    logger.info("Local File Collector for Ruarxive Database")
    logger.info("=" * 60)
    logger.info(f"Configuration:")
    logger.info(f"  Base path: {BASE_PATH}")
    logger.info(f"  Directory list file: {DIRLIST_FILE}")
    logger.info(f"  Output directory: {OUTPUT_DIR}")
    logger.info(f"  Current working directory: {os.getcwd()}")
    logger.info("=" * 60)
    
    # Create output directory if it doesn't exist
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    logger.debug(f"Output directory ready: {OUTPUT_DIR}")
    
    # Load directory list
    try:
        directories = load_directory_list_from_file(DIRLIST_FILE, logger)
        if not directories:
            logger.error("No directories to process")
            sys.exit(1)
        logger.info(f"Found {len(directories)} directories to process")
    except Exception as e:
        logger.error(f"Failed to load directory list: {e}")
        sys.exit(1)
    
    # Initialize collector
    collector = LocalFileCollector(base_path=BASE_PATH, logger=logger)
    
    overall_start = time.time()
    
    try:
        # Collect files
        logger.info(f"\nStarting file collection from {BASE_PATH}")
        files = collector.collect_files_from_directories(directories)
        logger.info(f"\nTotal files collected: {len(files)}")
        
        # Generate output filenames with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        jsonl_path = OUTPUT_DIR / f"files_{timestamp}.jsonl"
        csv_path = OUTPUT_DIR / f"files_{timestamp}.csv"
        
        # Save results
        logger.info(f"\nSaving results...")
        try:
            save_as_jsonl(files, str(jsonl_path), logger)
            save_as_csv(files, str(csv_path), logger)
        except Exception as e:
            logger.error(f"Failed to save results: {e}")
            raise
        
        overall_elapsed = time.time() - overall_start
        
        logger.info("=" * 60)
        logger.info("Collection complete!")
        logger.info(f"  Total time: {overall_elapsed:.2f}s ({overall_elapsed/60:.1f} minutes)")
        logger.info(f"  JSONL: {jsonl_path}")
        logger.info(f"  CSV: {csv_path}")
        logger.info(f"  Total files: {len(files)}")
        logger.info(f"  Total errors: {collector.stats['errors']}")
        logger.info("=" * 60)
        
    except KeyboardInterrupt:
        logger.warning("\n\nCollection interrupted by user")
        logger.info(f"Processed {collector.stats['files_processed']} files before interruption")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\nError during collection: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

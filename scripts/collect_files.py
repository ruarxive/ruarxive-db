#!/usr/bin/env python3
"""
SFTP file collector script for Ruarxive database.
Connects to SFTP server and collects file information from specified directories.

If the connection is lost, the collector stops with exit code 1. The directories completed before
that are still written; the interrupted one is left out entirely, so that site_export.py does not
take its partial listing for a complete one.
"""

import paramiko
import csv
import json
import os
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional
import sys
import logging
import time
from collections import defaultdict


class ConnectionLost(Exception):
    pass


class SFTPFileCollector:
    def __init__(self, host: str, port: int, username: Optional[str] = None, 
                 password: Optional[str] = None, key_file: Optional[str] = None,
                 logger: Optional[logging.Logger] = None):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_file = key_file
        self.client = None
        self.sftp = None
        self.logger = logger or logging.getLogger(__name__)
        self.not_collected: List[str] = []  # directories left out after a lost connection
        self.stats = {
            'files_processed': 0,
            'dirs_processed': 0,
            'errors': 0,
            'files_skipped': 0,
            'start_time': None,
            'last_progress_time': None
        }
    
    def connect(self):
        """Establish SFTP connection."""
        self.logger.info(f"Attempting to connect to SFTP server {self.host}:{self.port}")
        self.logger.debug(f"Connection parameters: username={self.username}, "
                         f"key_file={self.key_file if self.key_file else 'None'}, "
                         f"password={'***' if self.password else 'None'}")
        
        try:
            self.client = paramiko.SSHClient()
            self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            connect_start = time.time()
            
            # Use key file if provided, otherwise use password
            if self.key_file and os.path.exists(self.key_file):
                self.logger.debug(f"Using key file authentication: {self.key_file}")
                self.client.connect(
                    hostname=self.host,
                    port=self.port,
                    username=self.username,
                    key_filename=self.key_file,
                    timeout=30
                )
            elif self.password:
                self.logger.debug("Using password authentication")
                self.client.connect(
                    hostname=self.host,
                    port=self.port,
                    username=self.username,
                    password=self.password,
                    timeout=30
                )
            else:
                self.logger.debug("Attempting connection with default key locations")
                # Try with default key locations
                self.client.connect(
                    hostname=self.host,
                    port=self.port,
                    username=self.username,
                    timeout=30
                )
            
            connect_time = time.time() - connect_start
            self.logger.info(f"SSH connection established in {connect_time:.2f}s")
            
            self.sftp = self.client.open_sftp()
            self.logger.info(f"SFTP session opened successfully")
            self.logger.info(f"Connected to {self.host}:{self.port} as {self.username}")
            
            # Test connection by getting current directory
            try:
                cwd = self.sftp.getcwd()
                self.logger.debug(f"Current working directory: {cwd}")
            except:
                self.logger.warning("Could not determine current working directory")
            
            return True
        except paramiko.AuthenticationException as e:
            self.logger.error(f"Authentication failed: {e}")
            self.logger.error("Please check your username, password, or key file")
            return False
        except paramiko.SSHException as e:
            self.logger.error(f"SSH connection error: {e}")
            return False
        except Exception as e:
            self.logger.error(f"Error connecting to SFTP server: {e}", exc_info=True)
            return False
    
    def disconnect(self):
        """Close SFTP connection."""
        self.logger.info("Closing SFTP connection...")
        if self.sftp:
            try:
                self.sftp.close()
                self.logger.debug("SFTP session closed")
            except Exception as e:
                self.logger.warning(f"Error closing SFTP session: {e}")
        if self.client:
            try:
                self.client.close()
                self.logger.debug("SSH client closed")
            except Exception as e:
                self.logger.warning(f"Error closing SSH client: {e}")
        self.logger.info("Disconnected from SFTP server")
    
    def raise_if_disconnected(self, error: Exception) -> None:
        """Raise ConnectionLost if the error means that no further request can succeed."""
        transport = self.client.get_transport()
        if (isinstance(error, (EOFError, paramiko.SSHException))
                or transport is None or not transport.is_active() or self.sftp.get_channel().closed):
            raise ConnectionLost(str(error).strip(' :') or type(error).__name__) from error
    
    def list_files_recursive(self, remote_path: str) -> List[Dict]:
        """
        Recursively list all files in a directory and collect their information.
        Returns a list of dictionaries with file information.
        """
        files = []
        dir_count = 0
        file_count = 0
        error_count = 0
        
        def walk_directory(path: str, depth: int = 0):
            nonlocal dir_count, file_count, error_count
            indent = "  " * depth
            
            try:
                self.logger.debug(f"{indent}Scanning directory: {path}")
                list_start = time.time()
                items = self.sftp.listdir_attr(path)
                list_time = time.time() - list_start
                
                if list_time > 1.0:
                    self.logger.debug(f"{indent}  Directory listing took {list_time:.2f}s ({len(items)} items)")
                
                dir_count += 1
                self.stats['dirs_processed'] += 1
                
                for idx, item in enumerate(items):
                    full_path = f"{path}/{item.filename}" if path != "/" else f"/{item.filename}"
                    
                    # Progress update every 100 items
                    if (idx + 1) % 100 == 0:
                        elapsed = time.time() - self.stats['start_time'] if self.stats['start_time'] else 0
                        self.logger.debug(f"{indent}  Processed {idx + 1}/{len(items)} items in {path} "
                                        f"(total: {self.stats['files_processed']} files, "
                                        f"{self.stats['dirs_processed']} dirs, "
                                        f"{elapsed:.1f}s elapsed)")
                    
                    # Determine if it's a directory
                    is_dir = False
                    if item.st_mode is not None:
                        is_dir = (item.st_mode & 0o040000) != 0
                    else:
                        # Fallback: try to stat the item
                        try:
                            stat = self.sftp.stat(full_path)
                            is_dir = (stat.st_mode & 0o040000) != 0
                        except Exception as e:
                            self.raise_if_disconnected(e)
                            self.logger.debug(f"{indent}  Could not stat {full_path}: {e}")
                            is_dir = False
                    
                    if is_dir:
                        # Recursively process subdirectories
                        walk_directory(full_path, depth + 1)
                    else:
                        # It's a file, collect information
                        file_count += 1
                        self.stats['files_processed'] += 1
                        
                        try:
                            stat_start = time.time()
                            stat = self.sftp.stat(full_path)
                            stat_time = time.time() - stat_start
                            
                            file_info = {
                                'path': full_path,
                                'filename': item.filename,
                                'size': stat.st_size,
                                'modified': datetime.fromtimestamp(stat.st_mtime).isoformat(),
                                'permissions': oct(stat.st_mode)[-3:] if stat.st_mode else None,
                                'uid': stat.st_uid if hasattr(stat, 'st_uid') else None,
                                'gid': stat.st_gid if hasattr(stat, 'st_gid') else None,
                            }
                            files.append(file_info)
                            
                            # Log large files or slow stat operations
                            if stat.st_size > 100 * 1024 * 1024:  # > 100MB
                                self.logger.debug(f"{indent}  Large file: {item.filename} ({stat.st_size / (1024*1024):.1f} MB)")
                            if stat_time > 0.5:
                                self.logger.debug(f"{indent}  Slow stat for {item.filename}: {stat_time:.2f}s")
                                
                        except PermissionError as e:
                            error_count += 1
                            self.stats['errors'] += 1
                            self.logger.warning(f"{indent}  Permission denied for {full_path}: {e}")
                            # Still add basic info even if stat fails
                            files.append({
                                'path': full_path,
                                'filename': item.filename,
                                'size': None,
                                'modified': None,
                                'permissions': None,
                                'uid': None,
                                'gid': None,
                                'error': 'Permission denied'
                            })
                        except FileNotFoundError as e:
                            error_count += 1
                            self.stats['errors'] += 1
                            self.stats['files_skipped'] += 1
                            self.logger.warning(f"{indent}  File not found (may have been deleted): {full_path}")
                        except Exception as e:
                            self.raise_if_disconnected(e)
                            error_count += 1
                            self.stats['errors'] += 1
                            self.logger.warning(f"{indent}  Error getting file info for {full_path}: {e}")
                            # Still add basic info even if stat fails
                            files.append({
                                'path': full_path,
                                'filename': item.filename,
                                'size': None,
                                'modified': None,
                                'permissions': None,
                                'uid': None,
                                'gid': None,
                                'error': str(e)
                            })
                            
            except ConnectionLost:
                raise
            except PermissionError as e:
                error_count += 1
                self.stats['errors'] += 1
                self.logger.error(f"{indent}Permission denied accessing directory {path}: {e}")
            except Exception as e:
                self.raise_if_disconnected(e)
                error_count += 1
                self.stats['errors'] += 1
                self.logger.error(f"{indent}Error listing directory {path}: {e}", exc_info=True)
        
        self.logger.info(f"Starting recursive file collection from {remote_path}")
        self.stats['start_time'] = time.time()
        walk_directory(remote_path)
        elapsed = time.time() - self.stats['start_time']
        
        self.logger.info(f"Completed scanning {remote_path}: "
                        f"{file_count} files, {dir_count} directories, "
                        f"{error_count} errors in {elapsed:.2f}s")
        
        return files
    
    def collect_files_from_directories(self, base_path: str, directories: List[str]) -> List[Dict]:
        """
        Collect file information from multiple directories.
        
        Args:
            base_path: Base path on SFTP server (e.g., /pool2/archive/public)
            directories: List of directory names to process
        
        Returns:
            List of file information dictionaries
        """
        all_files = []
        total_dirs = len(directories)
        dir_stats = defaultdict(int)
        
        self.logger.info(f"Starting collection from {total_dirs} directories")
        self.stats['start_time'] = time.time()
        
        for dir_idx, directory in enumerate(directories, 1):
            remote_path = f"{base_path.rstrip('/')}/{directory}"
            dir_start_time = time.time()
            
            self.logger.info(f"[{dir_idx}/{total_dirs}] Processing directory: {remote_path}")
            
            try:
                # Check if directory exists
                self.logger.debug(f"Checking if directory exists: {remote_path}")
                stat_start = time.time()
                try:
                    dir_stat = self.sftp.stat(remote_path)
                except Exception as e:
                    self.raise_if_disconnected(e)
                    raise
                stat_time = time.time() - stat_start
                
                if stat_time > 1.0:
                    self.logger.debug(f"Directory stat took {stat_time:.2f}s")
                
                # Verify it's actually a directory
                if not (dir_stat.st_mode & 0o040000):
                    self.logger.warning(f"  {remote_path} exists but is not a directory, skipping")
                    continue
                
                self.logger.debug(f"Directory exists and is accessible")
                files = self.list_files_recursive(remote_path)
                
                dir_elapsed = time.time() - dir_start_time
                self.logger.info(f"  ✓ Found {len(files)} files in {directory} (took {dir_elapsed:.2f}s)")
                
                # Add directory name to each file info
                for file_info in files:
                    file_info['source_directory'] = directory
                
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
                    
            except ConnectionLost as e:
                self.stats['errors'] += 1
                self.not_collected = directories[dir_idx - 1:]
                self.logger.error(f"  ✗ Connection lost while processing {remote_path}: {e}")
                break
            except FileNotFoundError:
                self.logger.warning(f"  ✗ Directory {remote_path} not found, skipping")
                dir_stats[directory] = 0
            except PermissionError as e:
                self.logger.error(f"  ✗ Permission denied accessing {remote_path}: {e}")
                dir_stats[directory] = 0
                self.stats['errors'] += 1
            except Exception as e:
                self.logger.error(f"  ✗ Error processing {remote_path}: {e}", exc_info=True)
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
    
    # Add any additional fields that might be present (like 'error')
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


def load_directory_list(file_path: str, logger: Optional[logging.Logger] = None) -> List[str]:
    """Load directory list from file."""
    logger = logger or logging.getLogger(__name__)
    logger.debug(f"Loading directory list from {file_path}")
    
    if not os.path.exists(file_path):
        logger.error(f"Directory list file not found: {file_path}")
        raise FileNotFoundError(f"Directory list file not found: {file_path}")
    
    directories = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line_num, line in enumerate(f, 1):
            directory = line.strip()
            if directory and not directory.startswith('#'):
                directories.append(directory)
                logger.debug(f"  Added directory: {directory}")
            elif directory.startswith('#'):
                logger.debug(f"  Skipped comment on line {line_num}: {directory}")
    
    logger.info(f"Loaded {len(directories)} directories from {file_path}")
    return directories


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
        description='Collect file information from SFTP server',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('-v', '--verbose', action='store_true',
                       help='Enable verbose/debug logging')
    parser.add_argument('--log-file', type=str, default=None,
                       help='Save detailed logs to file')
    parser.add_argument('--dirs', nargs='+',
                       help='Only these top-level directories (default: all from data/reference/dirlist.txt)')
    args = parser.parse_args()
    if args.dirs:
        args.dirs = [d.strip('/') for d in args.dirs]
        # site_export.py replaces a top-level directory as a whole, so a listing of a part of it would hide the rest.
        nested = [d for d in args.dirs if '/' in d or d in ('', '.', '..')]
        if nested:
            parser.error(f"--dirs takes top-level directory names, not paths: {', '.join(nested)}")
    
    # Setup logging
    logger = setup_logging(verbose=args.verbose, log_file=args.log_file)
    
    # Configuration
    SFTP_HOST = os.getenv('SFTP_HOST')
    SFTP_PORT = int(os.getenv('SFTP_PORT', '22'))
    BASE_PATH = "/pool2/archive/public"
    DIRLIST_FILE = "data/reference/dirlist.txt"
    OUTPUT_DIR = "data/filelists"

    if not SFTP_HOST:
        logger.error("SFTP_HOST environment variable is required (optionally SFTP_PORT, default 22)")
        sys.exit(1)
    
    logger.info("=" * 60)
    logger.info("SFTP File Collector for Ruarxive Database")
    logger.info("=" * 60)
    logger.info(f"Configuration:")
    logger.info(f"  Host: {SFTP_HOST}:{SFTP_PORT}")
    logger.info(f"  Base path: {BASE_PATH}")
    logger.info(f"  Directories: {', '.join(args.dirs) if args.dirs else DIRLIST_FILE}")
    logger.info(f"  Output directory: {OUTPUT_DIR}")
    logger.info("=" * 60)
    
    # Create output directory if it doesn't exist
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    logger.debug(f"Output directory ready: {OUTPUT_DIR}")
    
    # Load directory list
    try:
        directories = args.dirs or load_directory_list(DIRLIST_FILE, logger)
        logger.info(f"Found {len(directories)} directories to process")
    except Exception as e:
        logger.error(f"Failed to load directory list: {e}")
        sys.exit(1)
    
    # Get credentials (you can modify this to use environment variables or config file)
    username = os.getenv('SFTP_USERNAME')
    password = os.getenv('SFTP_PASSWORD')
    key_file = os.getenv('SFTP_KEY_FILE')
    
    if not username:
        username = input("Enter SFTP username: ").strip()
        if not username:
            logger.error("Username is required")
            sys.exit(1)
    
    if not password and not key_file:
        import getpass
        password = getpass.getpass("Enter SFTP password (or press Enter to use key file): ").strip()
        if not password:
            key_file = input("Enter path to SSH key file (or press Enter for default): ").strip()
            if not key_file:
                key_file = None
    
    logger.debug(f"Using authentication: username={username}, "
                f"key_file={'set' if key_file else 'None'}, "
                f"password={'set' if password else 'None'}")
    
    # Initialize collector
    collector = SFTPFileCollector(
        host=SFTP_HOST,
        port=SFTP_PORT,
        username=username,
        password=password if password else None,
        key_file=key_file,
        logger=logger
    )
    
    overall_start = time.time()
    
    try:
        # Connect to SFTP server
        logger.info("Establishing SFTP connection...")
        if not collector.connect():
            logger.error("Failed to connect to SFTP server")
            sys.exit(1)
        
        # Collect files
        logger.info(f"\nStarting file collection from {BASE_PATH}")
        files = collector.collect_files_from_directories(BASE_PATH, directories)
        logger.info(f"\nTotal files collected: {len(files)}")
        if not files:
            logger.error("No files collected, no file list written")
            sys.exit(1)
        
        # Generate output filenames with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        jsonl_path = os.path.join(OUTPUT_DIR, f"files_{timestamp}.jsonl")
        csv_path = os.path.join(OUTPUT_DIR, f"files_{timestamp}.csv")
        
        # Save results
        logger.info(f"\nSaving results...")
        try:
            save_as_jsonl(files, jsonl_path, logger)
            save_as_csv(files, csv_path, logger)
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
        
        if collector.not_collected:
            logger.error(f"Connection lost, not collected: {', '.join(collector.not_collected)}")
            sys.exit(1)
        
    except KeyboardInterrupt:
        logger.warning("\n\nCollection interrupted by user")
        logger.info(f"Processed {collector.stats['files_processed']} files before interruption")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\nError during collection: {e}", exc_info=True)
        sys.exit(1)
    finally:
        collector.disconnect()


if __name__ == "__main__":
    main()

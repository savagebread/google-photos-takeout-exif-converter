#!/usr/bin/env python3
"""
exif-updater.py — Restore accurate dates to Google Photos Takeout exports.

Applies a priority chain to set filesystem timestamps:
  1. EXIF DateTimeOriginal / DateTimeDigitized  →  Most accurate
  2. Filename date pattern                      →  Very accurate
  3. Folder name "Photos from YYYY"             →  Year fallback
  4. Leave unchanged                            →  No reliable source

Dependencies: exiv2 (for EXIF reading), Python 3.8+

Usage:
    python3 exif-updater.py [DIRECTORY] [--dry-run] [--report FILE]

References:
    - Google Takeout JSON: https://takeoutjson.com/blog/supplemental-metadata-json-explained
    - Android camera naming: https://anyteamnames.com/blog/can-you-change-camera-file-name-android
    - Google Camera PXL: https://www.xda-developers.com/google-camera-7-5-changes-file-naming-scheme/
    - exiv2 docs: https://manpages.ubuntu.com/manpages/noble/man1/exiv2.1.html
"""

import subprocess
import re
import os
import sys
import argparse
from datetime import datetime
from collections import defaultdict


# Supported media file extensions
MEDIA_EXTENSIONS = {
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.tiff', '.heic', '.heif',
    '.mp4', '.mov', '.avi', '.mkv', '.webm', '.wmv', '.flv', '.3gp',
}

# Filename date patterns: (regex, source_name)
# Order matters — more specific patterns first
FILENAME_PATTERNS = [
    # Android camera: IMG_YYYYMMDD_HHMMSS_*
    (r'IMG_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})', 'IMG_YYYYMMDD_HHMMSS'),
    # Xiaomi multi-video: MVIMG_YYYYMMDD_HHMMSS_*
    (r'MVIMG_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})', 'MVIMG_YYYYMMDD_HHMMSS'),
    # Google Pixel camera (v7.5+): PXL_YYYYMMDD_HHMMSS*
    (r'PXL_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{3})', 'PXL_YYYYMMDD_HHMMSS'),
    # Samsung: YYYYMMDD_HHMMSS_*
    (r'^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})', 'SAMSUNG_YYYYMMDD_HHMMSS'),
    # Android screenshot: Screenshot_YYYYMMDD-HHMMSS_*
    (r'Screenshot_(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})', 'Screenshot_YYYYMMDD-HHMMSS'),
    # Browser download: download_YYYYMMDD_HHMMSS_*
    (r'download_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})', 'download_YYYYMMDD_HHMMSS'),
    # Facebook Messenger: FB_IMG_YYYYMMDD_HHMMSS
    (r'FB_IMG_(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})', 'FB_IMG_YYYYMMDD_HHMMSS'),
    # Panorama: PANO_YYYYMMDD_HHMMSS
    (r'PANO_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})', 'PANO_YYYYMMDD_HHMMSS'),
]


def find_media_files(root_dir):
    """Recursively find all media files, excluding JSON sidecars."""
    media_files = []
    for dirpath, _, filenames in os.walk(root_dir):
        for filename in filenames:
            ext = os.path.splitext(filename)[1].lower()
            if ext in MEDIA_EXTENSIONS and not filename.endswith('.supplemental-metadata.json'):
                media_files.append(os.path.join(dirpath, filename))
    return sorted(media_files)


def get_exif_date(filepath):
    """
    Extract date from EXIF DateTimeOriginal or DateTimeDigitized tags using exiv2.

    Returns a datetime object if found, None otherwise.

    Reference: exiv2 -g Date output format "YYYY:MM:DD HH:MM:SS"
    """
    try:
        result = subprocess.run(
            ['exiv2', '-p', 'a', filepath],
            capture_output=True,
            timeout=5,
        )
        # Decode with error handling for binary files
        try:
            stdout = result.stdout.decode('utf-8', errors='replace')
        except (UnicodeDecodeError, AttributeError):
            stdout = result.stdout.decode('latin-1', errors='replace')

        for line in stdout.split('\n'):
            # Match EXIF date tags
            if any(tag in line for tag in [
                'DateTimeOriginal',
                'DateTimeDigitized',
                'Exif.Image.DateTime',
            ]):
                # Parse "YYYY:MM:DD HH:MM:SS" format
                match = re.search(
                    r'(\d{4}):(\d{2}):(\d{2})\s+(\d{2}):(\d{2}):(\d{2})',
                    line,
                )
                if match:
                    year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
                    hour, minute, second = int(match.group(4)), int(match.group(5)), int(match.group(6))
                    if year > 0:  # Skip invalid year 0000
                        try:
                            return datetime(year, month, day, hour, minute, second)
                        except ValueError:
                            pass
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def extract_date_from_filename(filepath):
    """
    Extract a full date from the filename using known patterns.

    Returns (datetime, source_name) or (None, None) if no pattern matches.

    Supported patterns:
        IMG_YYYYMMDD_HHMMSS    — Android camera
        PXL_YYYYMMDD_HHMMSS    — Google Pixel Camera v7.5+
        Screenshot_YYYYMMDD-HHMMSS — Android screenshot
        download_YYYYMMDD_HHMMSS   — Browser download
        FB_IMG_YYYYMMDD_HHMMSS     — Facebook Messenger
        PANO_YYYYMMDD_HHMMSS       — Panorama photos
        MVIMG_YYYYMMDD_HHMMSS      — Xiaomi multi-video
        YYYYMMDD_HHMMSS            — Samsung camera (start of filename)
    """
    filename = os.path.basename(filepath)

    for pattern, source_name in FILENAME_PATTERNS:
        match = re.search(pattern, filename)
        if match:
            try:
                groups = match.groups()
                year = int(groups[0])
                month = int(groups[1])
                day = int(groups[2])
                hour = int(groups[3])
                minute = int(groups[4])
                second = int(groups[5])
                return datetime(year, month, day, hour, minute, second), source_name
            except (ValueError, IndexError):
                continue

    return None, None


def get_folder_year(filepath):
    """
    Extract year from folder name like 'Photos from 2014'.

    Returns a datetime (July 1, 12:00) for the year, or None if no year found.

    Google Takeout organizes photos into 'Photos from YYYY' folders based on
    their photoTakenTime. This is a reasonable fallback when no other date
    source is available.

    Reference: https://takeoutjson.com/blog/supplemental-metadata-json-explained
    """
    dirpath = os.path.dirname(filepath)
    parts = dirpath.split(os.sep)

    for part in parts:
        match = re.search(r'(\d{4})', part)
        if match:
            year = int(match.group(1))
            if 1968 <= year <= 2030:
                return datetime(year, 7, 1, 12, 0, 0)

    return None


def set_file_timestamp(filepath, dt):
    """Set the filesystem modification timestamp of a file."""
    ts = dt.timestamp()
    os.utime(filepath, (ts, ts))


def process_files(root_dir, dry_run=False, report_path=None):
    """
    Process all media files and apply timestamps.

    Args:
        root_dir: Root directory of the Google Photos Takeout
        dry_run: If True, only report what would be changed
        report_path: Optional path to write a detailed report

    Returns:
        Statistics dictionary
    """
    media_files = find_media_files(root_dir)
    total = len(media_files)

    stats = {
        'exif': 0,
        'filename': 0,
        'folder': 0,
        'unchanged': 0,
        'already_correct': 0,
        'errors': 0,
    }

    # Track filename date sources
    filename_sources = defaultdict(int)

    # Track folder year distribution
    folder_years = defaultdict(int)

    # Track unchanged files by folder
    unchanged_folders = defaultdict(int)

    # Track changes for report
    changes = []

    print(f"Found {total} media files in {root_dir}")
    print()

    for i, filepath in enumerate(media_files):
        if (i + 1) % 5000 == 0:
            print(f"  Progress: {i + 1}/{total}")

        # Get current timestamp
        try:
            current_stat = os.stat(filepath)
            current_mtime = datetime.fromtimestamp(current_stat.st_mtime)
        except OSError:
            stats['unchanged'] += 1
            continue

        # Priority 1: EXIF date
        dt = get_exif_date(filepath)
        source = 'exif'

        if dt:
            stats['exif'] += 1
        else:
            # Priority 2: Filename date
            dt, fn_source = extract_date_from_filename(filepath)
            if dt:
                stats['filename'] += 1
                filename_sources[fn_source] += 1
                source = f'filename({fn_source})'
            else:
                # Priority 3: Folder year
                dt = get_folder_year(filepath)
                if dt:
                    stats['folder'] += 1
                    folder_years[dt.year] += 1
                    source = 'folder_year'
                else:
                    stats['unchanged'] += 1
                    unchanged_folders[os.path.dirname(filepath).split(os.sep)[0] or '.'] += 1
                    continue

        # Check if date actually changed
        time_diff = abs((dt - current_mtime).total_seconds())
        if time_diff < 60:
            stats['already_correct'] += 1
            continue

        # Apply timestamp
        if not dry_run:
            try:
                set_file_timestamp(filepath, dt)
            except Exception as e:
                stats['errors'] += 1
                if stats['errors'] <= 10:
                    print(f"  Error on {filepath}: {e}")

        # Record change for report
        changes.append({
            'filepath': filepath,
            'old_date': current_mtime.strftime('%Y-%m-%d %H:%M:%S'),
            'new_date': dt.strftime('%Y-%m-%d %H:%M:%S'),
            'source': source,
        })

    # Print summary
    print()
    print("=" * 60)
    print("RESULTS")
    print("=" * 60)
    print(f"Total media files: {total}")
    print(f"  EXIF date applied:       {stats['exif']}")
    print(f"  Filename date applied:   {stats['filename']}")
    print(f"  Folder year applied:     {stats['folder']}")
    print(f"  Already had correct date: {stats['already_correct']}")
    print(f"  Unchanged (no date):     {stats['unchanged']}")
    print(f"  Errors:                  {stats['errors']}")
    print()

    # Filename date source breakdown
    if filename_sources:
        print("Filename date sources:")
        for source, count in sorted(filename_sources.items(), key=lambda x: -x[1]):
            print(f"  {source}: {count}")
        print()

    # Folder year distribution
    if folder_years:
        print("Folder year distribution:")
        for year in sorted(folder_years.keys()):
            print(f"  {year}: {folder_years[year]}")
        print()

    # Unchanged by folder
    if unchanged_folders:
        print("Unchanged files (no date source) by folder:")
        for folder, count in sorted(unchanged_folders.items(), key=lambda x: -x[1]):
            print(f"  {folder}: {count}")
        print()

    # Write report if requested
    if report_path:
        write_report(report_path, changes, stats)
        print(f"Detailed report written to: {report_path}")

    return stats


def write_report(report_path, changes, stats):
    """Write a detailed report of all changes."""
    with open(report_path, 'w') as f:
        f.write("exif-updater report\n")
        f.write("=" * 60 + "\n\n")

        f.write("SUMMARY\n")
        f.write("-" * 40 + "\n")
        f.write(f"Total files: {sum(stats.values())}\n")
        f.write(f"EXIF date applied:       {stats['exif']}\n")
        f.write(f"Filename date applied:   {stats['filename']}\n")
        f.write(f"Folder year applied:     {stats['folder']}\n")
        f.write(f"Already correct:         {stats['already_correct']}\n")
        f.write(f"Unchanged:               {stats['unchanged']}\n")
        f.write(f"Errors:                  {stats['errors']}\n")
        f.write("\n")

        f.write("CHANGES\n")
        f.write("-" * 40 + "\n")
        f.write(f"{'File':<60} {'Old Date':<20} {'New Date':<20} {'Source'}\n")
        f.write("-" * 120 + "\n")

        for change in changes:
            filepath = change['filepath']
            # Make path relative if possible
            try:
                relpath = os.path.relpath(filepath)
            except ValueError:
                relpath = filepath
            f.write(f"{relpath:<60} {change['old_date']:<20} {change['new_date']:<20} {change['source']}\n")


def main():
    parser = argparse.ArgumentParser(
        description='Restore accurate dates to Google Photos Takeout exports.',
        epilog=(
            'Examples:\n'
            '  python3 exif-updater.py /path/to/takeout\n'
            '  python3 exif-updater.py /path/to/takeout --dry-run\n'
            '  python3 exif-updater.py /path/to/takeout --report changes.txt\n'
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        'directory',
        nargs='?',
        default='.',
        help='Root directory of Google Photos Takeout (default: current directory)',
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Preview changes without modifying files',
    )
    parser.add_argument(
        '--report',
        metavar='FILE',
        help='Write a detailed report of changes to FILE',
    )

    args = parser.parse_args()

    root_dir = os.path.abspath(args.directory)
    if not os.path.isdir(root_dir):
        print(f"Error: '{root_dir}' is not a directory.")
        sys.exit(1)

    if args.dry_run:
        print("DRY RUN — no files will be modified\n")

    process_files(root_dir, dry_run=args.dry_run, report_path=args.report)


if __name__ == '__main__':
    main()

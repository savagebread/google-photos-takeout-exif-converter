# exif-updater

Restore accurate dates to Google Photos Takeout exports using a research-backed, multi-source approach.

## The Problem

When you export your Google Photos library via [Google Takeout](https://takeout.google.com/), the resulting files often have incorrect timestamps — typically the date you downloaded or extracted the archive, not the actual date the photo or video was captured.

This happens because Google Takeout separates metadata from the media files:

- **Media files** (`.jpg`, `.png`, `.mp4`, etc.) may have their original EXIF dates stripped during Google's upload/recompression process.
- **Supplemental metadata** is stored in companion JSON files alongside each photo.

As of late 2024, Google uses the filename pattern `FILENAME.jpg.supplemental-metadata.json` (previously `FILENAME.jpg.json`) to store the authoritative `photoTakenTime`, GPS coordinates, and other metadata. These files are not always paired correctly by file browsers, and the JSON data is not automatically written back into the media files.

Additionally, many files in the export have no embedded EXIF date at all — screenshots, WhatsApp images, edited copies, and many videos — leaving them with only the filesystem timestamp from when they were downloaded.

## How It Works

This tool applies a **priority chain** to determine the most accurate date for each file:

```
1. EXIF DateTimeOriginal / DateTimeDigitized  →  Most accurate (camera-embedded)
2. Filename date pattern                      →  Very accurate (built into filename)
3. Folder name "Photos from YYYY"             →  Reasonable (folder-level year)
4. Leave unchanged                            →  No reliable source available
```

### Source 1: EXIF Date (Priority 1)

Many photos retain their original EXIF date embedded in the file, even when the Google Takeout JSON is missing. Tools like `exiv2` and `exiftool` can read these tags:

- `Exif.Photo.DateTimeOriginal` — when the photo was taken
- `Exif.Photo.DateTimeDigitized` — when the image was digitized
- `Exif.Image.DateTime` — general date/time tag

**Why this is reliable:** These dates are written by the camera at capture time and are part of the file's binary structure. They are not affected by Google's cloud processing (when present).

**Reference:** [exiv2 documentation](https://manpages.ubuntu.com/manpages/noble/man1/exiv2.1.html), [ExifTool DateTimeOriginal](https://exiftool.org/)

### Source 2: Filename Date Patterns (Priority 2)

Android cameras and many apps embed timestamps directly in filenames. These patterns are well-documented and widely used:

| Pattern | Example | Source |
|---------|---------|--------|
| `IMG_YYYYMMDD_HHMMSS*` | `IMG_20210110_175901.jpg` | Android camera (Samsung, OnePlus, etc.) |
| `PXL_YYYYMMDD_HHMMSS*` | `PXL_20230330_184138390.jpg` | Google Pixel Camera (v7.5+) |
| `Screenshot_YYYYMMDD-HHMMSS*` | `Screenshot_20210128-142805_Photos.png` | Android screenshot |
| `download_YYYYMMDD_HHMMSS*` | `download_20160427_211618.jpg` | Browser downloads |
| `FB_IMG_YYYYMMDD_HHMMSS*` | `FB_IMG_1422856528932.jpg` | Facebook Messenger (Unix timestamp) |
| `PANO_YYYYMMDD_HHMMSS*` | `PANO_20160513_195225.jpg` | Panorama photos |
| `MVIMG_YYYYMMDD_HHMMSS*` | `MVIMG_20200219_184723.MP4` | Xiaomi multi-video |

**Why this is reliable:** These patterns are standardized across Android OEMs and major apps. The date/time is embedded at capture/download time, not when the file was uploaded to Google Photos.

**References:**
- [Android Camera File Naming](https://anyteamnames.com/blog/can-you-change-camera-file-name-android) — IMG_YYYYMMDD_HHMMSS convention
- [XDA: Camera file naming](https://xdaforums.com/t/change-camera-files-name-format-to-yyyymmdd_hhmmss-like-normal-phones.3528074)
- [Google Camera 7.5 PXL naming](https://www.xda-developers.com/google-camera-7-5-changes-file-naming-scheme-stops-saving-portrait-photos-separate-folders/)
- [Android Forensics](https://elitedigitalforensics.com/android-photos-videos-forensics) — YYYYMMDD_HHMMSS.jpg in DCIM/Camera/

### Source 3: Folder Year (Priority 3)

Google Takeout organizes photos into folders named `Photos from YYYY`. When no EXIF or filename date is available, the folder year provides a reasonable fallback.

**Why this is reasonable:** Google places photos in these folders based on their `photoTakenTime` from the JSON metadata. While not precise, it's far more accurate than the download date.

**Reference:** [Google Takeout folder structure](https://takeoutjson.com/blog/supplemental-metadata-json-explained)

### Source 4: Unchanged (No Date Source)

Files in non-year-named folders (e.g., `lmaomemes`, `Art-Wallpapers`, `Hims, Princess & 7 others`) that lack EXIF dates and have no date pattern in their filenames retain their original filesystem timestamp.

## Dependencies

| Tool | Purpose | Install |
|------|---------|---------|
| `exiv2` | Read EXIF DateTimeOriginal/DateTimeDigitized | `sudo apt install exiv2` (Debian/Ubuntu) |
| Python 3.8+ | Main script runtime | Pre-installed on most systems |

**Note:** `exiftool` is an alternative to `exiv2` and can be used instead. The script currently uses `exiv2` but can be adapted.

## Usage

### Quick Start

```bash
cd /path/to/your/google-photos-takeout

# Run the updater
python3 exif-updater.py

# Or use the wrapper script
./run.sh
```

### With a Dry Run (Preview Changes)

```bash
python3 exif-updater.py --dry-run
```

### Specify a Different Root Directory

```bash
python3 exif-updater.py /path/to/takeout
```

### Output a Report

```bash
python3 exif-updater.py --report report.txt
```

## What Gets Changed

The tool modifies the **filesystem modification timestamp** (`mtime`) of each media file. It does **not**:

- Modify the media file contents
- Write dates into EXIF (that requires `exiftool` or `exiv2` write mode)
- Rename any files
- Delete or move anything

## Typical Results

Based on a real Google Photos Takeout export with 33,062 files:

| Source | Files Updated | Accuracy |
|--------|--------------|----------|
| EXIF date | ~9,900 | Exact date and time |
| Filename date | ~7,400 | Exact date and time |
| Folder year | ~1,600 | Year only (July 1 default) |
| Unchanged | ~15,700 | Download date (no source) |

**~75% of files** receive an exact date; **~100%** of year-named folder files receive at least the correct year.

## Limitations

1. **EXIF dates may be missing** — Google's upload process sometimes strips EXIF data, especially for screenshots, edited copies, and videos.
2. **Facebook timestamps** — `FB_IMG_` files use a Unix timestamp that may be in seconds or milliseconds depending on the source. This tool assumes seconds.
3. **Non-Android files** — iOS filenames (`IMG_XXXX.HEIC`) don't always contain dates. iPhone photos typically retain EXIF dates, which this tool handles.
4. **Timezone** — EXIF dates are stored in local time (not UTC). The filesystem timestamp will reflect your system's timezone.
5. **Filename dates are local time** — The `IMG_YYYYMMDD_HHMMSS` pattern uses the device's local time, which may differ from UTC if the device was in a different timezone when the photo was taken.

## Related Tools

- [FolioSort](https://www.foliosort.app/) — GUI tool that pairs JSON sidecars and writes dates into EXIF
- [Metadata Fixer](https://metadatafixer.com/) — Web-based Google Takeout metadata restoration
- [Metadata Cleaner](https://metadatacleaner.app/) — EXIF date extraction and writing
- [Takeout Reader](https://takeoutreader.com/) — JSON metadata viewer and date fixer

## Changelog

### v1.0.0 (2025-12-12)
- Initial release
- EXIF → Filename → Folder year priority chain
- Support for 7 filename date patterns
- Dry run mode
- Report generation

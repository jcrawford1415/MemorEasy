from .media_processing import (
    merge_mp4_with_overlay,
    merge_jpg_with_overlay
)
from .metadata import (
    write_exif,
)
from .exceptions import (
    DownloadError,
    DependencyError
)
from .dependencies import find_dependency
from pathlib import Path
from shutil import copy2, rmtree
from zipfile import ZIP_DEFLATED, ZipFile
import datetime

# =========================================================================== #


def parse_filename_datetime(
    filename: str,
    memories_dir: Path = Path("./memories"),
) -> datetime.datetime:

    path = memories_dir / filename
    timestamp = path.stat().st_mtime
    datestamp = datetime.datetime.fromtimestamp(timestamp,
                                                tz=datetime.timezone.utc)

    return datestamp.replace(tzinfo=datetime.timezone.utc)


def parse_metadata_datetime(date_str: str) -> datetime.datetime:

    clean_date = date_str.replace("UTC", "").strip()
    dt = datetime.datetime.strptime(clean_date, "%Y-%m-%d %H:%M:%S")
    return dt.replace(tzinfo=datetime.timezone.utc)


def scan_memories(
    memories: list[dict[str, str]],
    memories_dir: Path = Path("./memories"),
    output_dir: Path = Path("./output"),
) -> None:

    MEMORIES_DIR = Path(memories_dir)
    OUTPUT_DIR = Path(output_dir)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # output/ is a staging area for this run; stale files must not survive.
    for existing_path in OUTPUT_DIR.iterdir():
        if existing_path.is_dir():
            rmtree(existing_path)
        else:
            existing_path.unlink()

    overlay_map = {}
    main_files = []
    unmatched_files = []
    zip_files = []

    # Find overlay images for corresponding main files and store in map
    for file in MEMORIES_DIR.iterdir():

        if not file.is_file():
            continue

        name = file.name

        if "-overlay" in name:
            # Key example:
            # 2025-11-15_UUID
            key = name.replace("-overlay.png", "")
            overlay_map[key] = file

        elif "-main" in name:
            main_files.append(file)

    # Sort on modification date instead of file name
    main_files.sort(
        key=lambda p: p.stat().st_mtime,
        reverse=True  # newest first
    )

    file_idx = 0
    mem_idx = 0
    total_files = len(main_files)
    total_memories = len(memories)

    # Find ffmpeg dependency
    try:
        ffmpeg_path = find_dependency("ffmpeg")
    except DependencyError:
        raise  # Re-raise to be handled by caller

    # Find exiftool dependency
    try:
        exiftool_path = find_dependency("exiftool")
    except DependencyError:
        raise

    while file_idx < total_files and mem_idx < total_memories:
        file_path = main_files[file_idx]
        current_memory = memories[mem_idx]

        print(
            f"\rProcessing {file_idx + 1}/{total_files}: {file_path}...",
            end="",
            flush=True
        )

        date_str = current_memory["date"]
        lat = current_memory["lat"]
        lon = current_memory["lon"]

        file_dt = parse_filename_datetime(file_path.name, MEMORIES_DIR)
        memory_dt = parse_metadata_datetime(date_str)

        BUFFER_SECONDS = 10
        BUFFER_MINUTES = 2
        max_time_difference = datetime.timedelta(
            minutes=BUFFER_MINUTES,
            seconds=BUFFER_SECONDS,
        )

        if abs(file_dt - memory_dt) <= max_time_difference:
            try:
                # Format: "2025-12-09 11:10:51 UTC" -> "2025-12-09-111051"
                name = date_str.replace(" ", "-")[:-4]
                name = name.replace(":", "")
            except DownloadError as e:
                print(
                    f"\nMemory {mem_idx}: Invalid date format '{date_str}',\
                        skipping: {e}"
                     )
                continue

            output_path = OUTPUT_DIR / file_path.name
            copy2(file_path, output_path)
            write_exif(output_path, date_str, lat, lon, exiftool_path)

            # Check if there is an overlay image for corresponding main
            key = file_path.stem.replace("-main", "")
            overlay_file = overlay_map.get(key)

            ext = file_path.suffix.lower()

            # A matched file without an overlay has no combined output.
            # Preserve it as an original in the clean export ZIP.
            if overlay_file is None:
                zip_files.append(output_path)

            # Combine found MP4 with overlay
            if ext == ".mp4" and overlay_file is not None:
                combined_path = merge_mp4_with_overlay(
                                    file_path,
                                    overlay_file,
                                    ffmpeg_path,
                                    OUTPUT_DIR)
                write_exif(combined_path, date_str, lat, lon, exiftool_path)
                zip_files.append(combined_path)

            # Combine found JPG with overlay
            if ext == ".jpg" and overlay_file is not None:
                combined_path = merge_jpg_with_overlay(
                    file_path, overlay_file, OUTPUT_DIR
                )
                write_exif(combined_path, date_str, lat, lon, exiftool_path)
                zip_files.append(combined_path)

            file_idx += 1
            mem_idx += 1

        elif file_dt < memory_dt:
            mem_idx += 1

        elif file_dt > memory_dt:
            unmatched_files.append(file_path)
            file_idx += 1

    if mem_idx >= total_memories:
        unmatched_files.extend(main_files[file_idx:])

    if unmatched_files:
        print("\nFiles without matching memory metadata (copied to output/):")
        for unmatched_file in unmatched_files:
            output_path = OUTPUT_DIR / unmatched_file.name
            copy2(unmatched_file, output_path)
            zip_files.append(output_path)
            print(f"  {unmatched_file}")

    archive_path = OUTPUT_DIR / "memories.zip"
    archived_count = 0
    with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
        for output_file in sorted(set(zip_files)):
            if not output_file.is_file():
                continue
            archive.write(output_file, output_file.relative_to(OUTPUT_DIR))
            archived_count += 1

    print(f"\nCreated {archive_path} with {archived_count} memory file(s).")

    for staged_path in OUTPUT_DIR.iterdir():
        if staged_path == archive_path:
            continue
        if staged_path.is_dir():
            rmtree(staged_path)
        else:
            staged_path.unlink()

from pathlib import Path, PurePosixPath, PureWindowsPath
from shutil import copyfileobj
from stat import S_ISLNK
import os
import struct
from zipfile import BadZipFile, ZipFile, ZipInfo

from .exceptions import ZipExtractionError


IMPORT_FOLDERS = {"html", "json", "memories"}
COPY_BUFFER_SIZE = 1024 * 1024


def _relative_import_path(member: ZipInfo) -> Path | None:
    name = member.filename
    windows_path = PureWindowsPath(name)

    if (
        not name
        or "\x00" in name
        or "\\" in name
        or name.startswith("/")
        or windows_path.is_absolute()
        or windows_path.drive
        or any(part == ".." for part in name.split("/"))
    ):
        raise ZipExtractionError(
            f"Unsafe path in ZIP archive: {name!r}"
        )

    if S_ISLNK(member.external_attr >> 16):
        raise ZipExtractionError(
            f"Symbolic links are not supported in ZIP archives: {name!r}"
        )

    if member.is_dir():
        return None

    parts = PurePosixPath(name).parts
    for index, part in enumerate(parts):
        folder = part.lower()
        if folder in IMPORT_FOLDERS and index + 1 < len(parts):
            relative_parts = parts[index + 1:]
            if folder == "memories" and relative_parts[-1].lower() == "memories.html":
                return None
            return Path(folder, *relative_parts)

    return None


def _files_match(archive: ZipFile, member: ZipInfo, destination: Path) -> bool:
    if destination.stat().st_size != member.file_size:
        return False

    with archive.open(member) as source, destination.open("rb") as existing:
        while True:
            source_chunk = source.read(COPY_BUFFER_SIZE)
            existing_chunk = existing.read(COPY_BUFFER_SIZE)
            if source_chunk != existing_chunk:
                return False
            if not source_chunk:
                return True


def _extended_mtime(member: ZipInfo) -> float | None:
    offset = 0
    while offset + 4 <= len(member.extra):
        field_id, field_size = struct.unpack_from("<HH", member.extra, offset)
        data_start = offset + 4
        data_end = data_start + field_size
        if data_end > len(member.extra):
            raise ZipExtractionError(
                f"Malformed ZIP metadata for {member.filename!r}"
            )

        if field_id == 0x5455 and field_size >= 1:
            flags = member.extra[data_start]
            if flags & 1:
                if field_size < 5:
                    raise ZipExtractionError(
                        f"Incomplete ZIP timestamp for {member.filename!r}"
                    )
                return float(
                    struct.unpack_from("<I", member.extra, data_start + 1)[0]
                )

        offset = data_end

    return None


def _restore_member_mtime(
    archive: ZipFile,
    member: ZipInfo,
    destination: Path,
) -> None:
    member_mtime = _extended_mtime(member)
    if member_mtime is None:
        return

    current_stat = destination.stat()
    if abs(current_stat.st_mtime - member_mtime) <= 1:
        return
    if not _files_match(archive, member, destination):
        return

    try:
        os.utime(destination, (current_stat.st_atime, member_mtime))
    except OSError as error:
        raise ZipExtractionError(
            f"Could not restore timestamp for {destination}: {error}"
        ) from error


def _set_member_mtime(member: ZipInfo, destination: Path) -> None:
    member_mtime = _extended_mtime(member)
    if member_mtime is None:
        return

    try:
        os.utime(destination, (member_mtime, member_mtime))
    except OSError as error:
        raise ZipExtractionError(
            f"Could not restore timestamp for {destination}: {error}"
        ) from error


def _copy_member(
    archive: ZipFile,
    member: ZipInfo,
    import_dir: Path,
    relative_path: Path,
    files_written_this_run: set[Path],
) -> bool:
    destination = import_dir / relative_path
    import_root = import_dir.resolve()

    try:
        destination.resolve().relative_to(import_root)
    except ValueError as error:
        raise ZipExtractionError(
            f"ZIP member resolves outside the import folder: {member.filename!r}"
        ) from error

    if destination.exists():
        if not destination.is_file():
            raise ZipExtractionError(
                f"Import destination is not a regular file: {destination}"
            )
        if relative_path not in files_written_this_run:
            _restore_member_mtime(archive, member, destination)
            return False
        if _files_match(archive, member, destination):
            return False
        raise ZipExtractionError(
            f"Conflicting files have the same import path: {relative_path}"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with archive.open(member) as source, destination.open("xb") as output:
            created = True
            copyfileobj(source, output, COPY_BUFFER_SIZE)
    except Exception:
        if created:
            destination.unlink(missing_ok=True)
        raise

    _set_member_mtime(member, destination)
    files_written_this_run.add(relative_path)
    return True


def _import_archive(
    archive_path: Path,
    import_dir: Path,
    files_written_this_run: set[Path],
) -> int:
    imported_count = 0
    try:
        with ZipFile(archive_path) as archive:
            for member in archive.infolist():
                relative_path = _relative_import_path(member)
                if relative_path is None:
                    continue
                if _copy_member(
                    archive,
                    member,
                    import_dir,
                    relative_path,
                    files_written_this_run,
                ):
                    imported_count += 1
    except ZipExtractionError:
        raise
    except (BadZipFile, OSError, RuntimeError, NotImplementedError) as error:
        raise ZipExtractionError(
            f"Could not read {archive_path.name}: {error}"
        ) from error

    return imported_count


def prepare_import(
    import_dir: Path = Path("./import"),
) -> tuple[Path, Path]:
    import_dir = Path(import_dir)
    import_dir.mkdir(parents=True, exist_ok=True)
    archive_dir = import_dir / "zips"

    if archive_dir.exists() and not archive_dir.is_dir():
        raise ZipExtractionError(f"ZIP input path is not a folder: {archive_dir}")
    archive_dir.mkdir(parents=True, exist_ok=True)

    archives = (
        sorted(
            (path for path in archive_dir.iterdir() if path.suffix.lower() == ".zip"),
            key=lambda path: path.name.lower(),
        )
        if archive_dir.is_dir()
        else []
    )

    imported_count = 0
    files_written_this_run: set[Path] = set()
    for archive_path in archives:
        print(f"Importing {archive_path.name}...")
        imported_count += _import_archive(
            archive_path,
            import_dir,
            files_written_this_run,
        )

    import_history = import_dir / "html" / "memories_history.html"
    import_memories = import_dir / "memories"
    if archives:
        print(f"Imported {imported_count} file(s) from {len(archives)} ZIP archive(s).")

    if archives or import_history.exists() or import_memories.exists():
        return import_history, import_memories

    return Path("./memories_history.html"), Path("./memories")
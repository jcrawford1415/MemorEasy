import traceback
import sys
from pathlib import Path

from .exceptions import InvalidInputFileError, ParseError, ZipExtractionError
from .parsers import parse_html, parse_snapchat_memories
from .memory_handling import scan_memories
from .archive_import import prepare_import
# =========================================================================== #


def main():

    print(r"""
███╗   ███╗███████╗███╗   ███╗ ██████╗ ██████╗ ███████╗ █████╗ ███████╗██╗   ██╗
████╗ ████║██╔════╝████╗ ████║██╔═══██╗██╔══██╗██╔════╝██╔══██╗██╔════╝╚██╗ ██╔╝
██╔████╔██║█████╗  ██╔████╔██║██║   ██║██████╔╝█████╗  ███████║███████╗ ╚████╔╝
██║╚██╔╝██║██╔══╝  ██║╚██╔╝██║██║   ██║██╔══██╗██╔══╝  ██╔══██║╚════██║  ╚██╔╝
██║ ╚═╝ ██║███████╗██║ ╚═╝ ██║╚██████╔╝██║  ██║███████╗██║  ██║███████║   ██║
╚═╝     ╚═╝╚══════╝╚═╝     ╚═╝ ╚═════╝ ╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝╚══════╝   ╚═╝
    """)

    try:
        base_dir = Path.cwd()
        import_dir = base_dir / "import"
        output_dir = base_dir / "output"
        output_dir.mkdir(parents=True, exist_ok=True)

        history_file, memories_dir = prepare_import(import_dir)
        archive_dir = import_dir / "zips"

        if not history_file.exists():
            print("\nNo Snapchat export ZIPs or extracted memories were found.")
            print(f"Place one or more Snapchat export .zip files in: {archive_dir}")
            print("Then run MemorEasy again.")
            input("\nPress Enter to exit...")
            return

        html_text = parse_html(history_file)
        memories = parse_snapchat_memories(html_text)
        scan_memories(memories, memories_dir, output_dir)
        input("\nPress Enter to exit...")

    except InvalidInputFileError as e:
        print(f"\nInvalid file: {e}")
        input("\nPress Enter to exit...")
        sys.exit(1)
    except ParseError as e:
        print(f"\nParse error: {e}")
        input("\nPress Enter to exit...")
        sys.exit(1)
    except ZipExtractionError as e:
        print(f"\nZIP import error: {e}")
        input("\nPress Enter to exit...")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\nDownload cancelled by user")
        sys.exit(130)
    except Exception as e:
        print(f"\nUnexpected error: {e}")
        traceback.print_exc()
        input("\nPress Enter to exit...")
        sys.exit(1)

# =========================================================================== #

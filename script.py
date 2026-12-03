import os
import sys
from pathlib import Path

from src.main import main


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).resolve().parent
    else:
        base_dir = Path(__file__).resolve().parent

    os.chdir(base_dir)
    main()

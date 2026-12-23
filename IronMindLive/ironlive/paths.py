"""Finds the RSMod server folder, wherever this folder was unzipped."""
from pathlib import Path

SERVER = Path("project/rsmod-src/rsmod-main")


def server_folder():
    here = Path(__file__).resolve()
    home = Path.home()
    for base in (*here.parents, home / "Desktop", home / "OneDrive" / "Desktop"):
        if (base / SERVER).is_dir():
            return base / SERVER
    return None

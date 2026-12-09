import os
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from zoneinfo import ZoneInfo

from data import guild_data


BACKUP_DAYS = 14
SWEDEN_TZ = ZoneInfo("Europe/Stockholm")


def create_guild_backup() -> tuple[Path | None, int]:
    source = guild_data.GUILDS_ROOT
    files = sorted(path for path in source.glob("*/*.json") if path.parent.name.isdigit())
    if not files:
        return None, 0
    destination = source.parent / "guild-backups"
    destination.mkdir(parents=True, exist_ok=True)
    date = datetime.now(SWEDEN_TZ).date().isoformat()
    snapshot = destination / f"guild-data-{date}.zip"
    if snapshot.exists():
        return snapshot, 0
    temporary = snapshot.with_suffix(".tmp")
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            for path in files:
                # Read only per-guild runtime JSON. Bot credentials are outside this tree.
                archive.write(path, Path("guilds") / path.relative_to(source))
        with ZipFile(temporary) as archive:
            if archive.testzip() is not None:
                raise OSError("Guild backup failed its integrity check")
        os.replace(temporary, snapshot)
    finally:
        temporary.unlink(missing_ok=True)
    previous = sorted(destination.glob("guild-data-????-??-??.zip"), reverse=True)
    for expired in previous[BACKUP_DAYS:]:
        expired.unlink()
    return snapshot, len(files)

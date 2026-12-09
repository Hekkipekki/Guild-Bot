import json
import logging
import os
from tempfile import NamedTemporaryFile
from pathlib import Path
from typing import Any


DATA_ROOT = Path(__file__).resolve().parent
GUILDS_ROOT = DATA_ROOT / "guilds"
logger = logging.getLogger(__name__)


DEFAULT_GUILD_FILES = {
    "guild_settings.json": {},
    "signups.json": {},
    "characters.json": {},
    "raid_templates.json": {},
}


def get_guild_dir(guild_id: int | str) -> Path:
    return GUILDS_ROOT / str(guild_id)


def get_guild_file(guild_id: int | str, filename: str) -> Path:
    return get_guild_dir(guild_id) / filename


def ensure_guild_files(guild_id: int | str) -> None:
    guild_dir = get_guild_dir(guild_id)
    guild_dir.mkdir(parents=True, exist_ok=True)

    for filename, default_data in DEFAULT_GUILD_FILES.items():
        path = guild_dir / filename
        if not path.exists():
            write_json(path, read_json(path, default_data))


def read_json(path: Path, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if data is not None else default
    except FileNotFoundError:
        pass
    except (UnicodeError, ValueError, OSError):
        logger.warning("Could not read %s, checking its backup", path.name)
    if path.is_relative_to(GUILDS_ROOT):
        try:
            return json.loads(path.with_suffix(".json.bak").read_text(encoding="utf-8"))
        except (UnicodeError, ValueError, OSError):
            pass
    return default


def _replace_text(path: Path, content: str) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, data: Any, *, indent: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    content = json.dumps(data, indent=indent, ensure_ascii=False)
    if path.is_relative_to(GUILDS_ROOT) and path.exists():
        try:
            previous = path.read_text(encoding="utf-8")
            json.loads(previous)
        except (json.JSONDecodeError, UnicodeError):
            logger.warning("Preserving the last readable backup for %s", path.name)
        else:
            if previous == content:
                return
            _replace_text(path.with_suffix(".json.bak"), previous)
    _replace_text(path, content)

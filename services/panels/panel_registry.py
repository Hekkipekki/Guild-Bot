from services.scheduling.scheduling_panel_service import SCHEDULING_PANEL, get_team_scheduling_panels
from services.professions.profession_service import get_profession_panels


def get_permanent_panels(guild_id: int):
    return (SCHEDULING_PANEL, *get_team_scheduling_panels(guild_id), *get_profession_panels(guild_id))

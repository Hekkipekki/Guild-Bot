from services.scheduling.scheduling_panel_service import SCHEDULING_PANEL, get_team_scheduling_panels


def get_permanent_panels(guild_id: int):
    return (SCHEDULING_PANEL, *get_team_scheduling_panels(guild_id))

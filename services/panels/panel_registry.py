from services.scheduling.scheduling_panel_service import SCHEDULING_PANEL


PERMANENT_PANELS = (
    SCHEDULING_PANEL,
)

PERMANENT_PANELS_BY_KEY = {
    panel.key: panel
    for panel in PERMANENT_PANELS
}

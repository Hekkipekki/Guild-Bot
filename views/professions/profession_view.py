import asyncio
from functools import partial

import discord

from services.professions.profession_service import (
    CATALOG,
    OVERVIEW,
    PANEL_NAMES,
    PROFESSION_NAMES,
    available_professions,
    change_recipes,
    load_professions,
    recipe_line,
    refresh_professions,
)
from services.professions.recipe_matching import match_recipes
from utils.discord_utils import delete_interaction_after
from views.professions.recipe_match_view import RecipeListModal


PAGE_SIZE = 25
PANEL_IDLE_SECONDS = 30
MAX_EMBED_DESCRIPTION = 4096
NO_PINGS = discord.AllowedMentions.none()
PROFESSION_ICONS = {
    "alchemy": "⚗️",
    "blacksmithing": "⚒️",
    "armorsmith": "🛡️",
    "weaponsmith": "⚔️",
    "axesmith": "🪓",
    "hammersmith": "🔨",
    "swordsmith": "🗡️",
    "enchanting": "✨",
    "leatherworking": "🪡",
    "dragonscale": "🐉",
    "elemental": "🔥",
    "tribal": "🐾",
    "tailoring": "🧵",
}
PROFESSION_BUTTON_LABELS = {
    "blacksmithing": "Blacksmithing",
    "leatherworking": "Leatherworking",
    "armorsmith": "Armorsmith",
    "weaponsmith": "Weaponsmith",
    "axesmith": "Axesmith",
    "hammersmith": "Hammersmith",
    "swordsmith": "Swordsmith",
    "dragonscale": "Dragonscale",
    "elemental": "Elemental",
    "tribal": "Tribal",
}


class ProfessionPublicView(discord.ui.View):
    def __init__(self, key: str):
        super().__init__(timeout=None)
        self.key = key
        open_button = discord.ui.Button(label="Find or List Recipes", custom_id=f"professions:open:{key}")
        open_button.callback = self.open_recipes
        self.add_item(open_button)

    async def open_recipes(self, interaction: discord.Interaction):
        panels = load_professions(interaction.guild_id)["panels"]
        panel = panels.get(self.key)
        message_id_key = "controls_message_id" if self.key == OVERVIEW else "message_id"
        if not panel or panel.get(message_id_key) != interaction.message.id:
            await interaction.response.send_message("This profession directory has been moved or disabled.", ephemeral=True)
            return
        choices = available_professions(panels)
        if not choices:
            await interaction.response.send_message("A server admin needs to configure a profession channel first.", ephemeral=True)
            return
        if self.key == OVERVIEW:
            view = ProfessionPickerView(interaction.guild_id, interaction.user.id, choices)
            await interaction.response.send_message(view.prompt, view=view, ephemeral=True, allowed_mentions=NO_PINGS)
        else:
            view = ProfessionRecipeView(interaction.guild_id, interaction.user.id, self.key, [self.key])
            await interaction.response.send_message(embed=view.embed(), view=view, ephemeral=True, allowed_mentions=NO_PINGS)
        view.reset_idle_timer(interaction)


class RecipeSearchModal(discord.ui.Modal, title="Search recipes"):
    keyword = discord.ui.TextInput(label="Item name or category", required=False, max_length=80)

    def __init__(self, view):
        super().__init__()
        self.recipe_view = view
        self.keyword.default = view.query

    async def on_submit(self, interaction: discord.Interaction):
        if not await self.recipe_view.interaction_check(interaction):
            return
        self.recipe_view.query = self.keyword.value.strip()
        self.recipe_view.page = 0
        await self.recipe_view.redraw(interaction)


class PrivateProfessionView(discord.ui.View):
    def __init__(self, guild_id: int, owner_id: int):
        super().__init__(timeout=600)
        self.guild_id = guild_id
        self.owner_id = owner_id
        self._message_interaction: discord.Interaction | None = None
        self._idle_task: asyncio.Task | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id or interaction.guild_id != self.guild_id:
            return False
        if self._idle_task is not None and self._idle_task.done():
            await interaction.response.send_message(
                "This panel closed. Open **Find or List Recipes** to continue.", ephemeral=True,
                delete_after=PANEL_IDLE_SECONDS,
            )
            return False
        self.reset_idle_timer()
        return True

    def reset_idle_timer(self, interaction: discord.Interaction | None = None):
        if interaction is not None:
            self._message_interaction = interaction
        if self._message_interaction is None:
            return
        if self._idle_task is not None:
            self._idle_task.cancel()
        self._idle_task = asyncio.create_task(
            delete_interaction_after(self._message_interaction, PANEL_IDLE_SECONDS)
        )

    def switch_view(self, interaction: discord.Interaction, view):
        if self._idle_task is not None:
            self._idle_task.cancel()
        self.stop()
        view.reset_idle_timer(interaction)


class ProfessionPickerView(PrivateProfessionView):
    prompt = "Choose a profession to find a crafter or list your recipes."

    def __init__(self, guild_id: int, owner_id: int, choices: list[str]):
        super().__init__(guild_id, owner_id)
        self.choices = choices
        rows = (
            ("alchemy", "blacksmithing", "enchanting", "leatherworking", "tailoring"),
            ("armorsmith", "weaponsmith", "axesmith", "hammersmith", "swordsmith"),
            ("dragonscale", "elemental", "tribal"),
        )
        for row, keys in enumerate(rows):
            for key in keys:
                if key in choices:
                    button = discord.ui.Button(
                        label=PROFESSION_BUTTON_LABELS.get(key, PROFESSION_NAMES[key]),
                        emoji=PROFESSION_ICONS[key],
                        style=discord.ButtonStyle.primary if row == 0 else discord.ButtonStyle.secondary,
                        row=row,
                    )
                    button.callback = partial(self.choose_profession, key)
                    self.add_item(button)

    async def choose_profession(self, key: str, interaction: discord.Interaction):
        panels = load_professions(self.guild_id)["panels"]
        if OVERVIEW not in panels:
            await interaction.response.edit_message(
                content="This profession directory has been disabled.", view=None,
            )
            return
        view = ProfessionRecipeView(self.guild_id, self.owner_id, key, self.choices)
        await interaction.response.edit_message(content=None, embed=view.embed(), view=view, allowed_mentions=NO_PINGS)
        self.switch_view(interaction, view)


class ProfessionRecipeView(PrivateProfessionView):
    def __init__(self, guild_id: int, owner_id: int, profession: str, choices: list[str]):
        super().__init__(guild_id, owner_id)
        self.profession = profession
        self.choices = choices
        self.page = 0
        self.query = ""
        self.pending: dict[str, bool] = {}
        self.rebuild()

    def rebuild(self):
        for item in list(self.children):
            if isinstance(item, discord.ui.Select):
                self.remove_item(item)

        data = load_professions(self.guild_id)
        self.contacts = data["recipes"].get(self.profession, {})
        self.available = self.profession in available_professions(data["panels"])
        recipes = CATALOG[self.profession]["recipes"]
        query = self.query.casefold()
        matches = [name for name, category in sorted(recipes.items(), key=lambda item: (item[1], item[0].casefold()))
                   if query in name.casefold() or query in category.casefold()]
        if query and not matches:
            matches = list(match_recipes([self.query], recipes)[0].candidates)
        self.result_count = len(matches)
        self.last_page = 0 if query else max(0, (len(matches) - 1) // PAGE_SIZE)
        self.page = min(self.page, self.last_page)
        start = self.page * PAGE_SIZE
        self.visible = matches[start:start + PAGE_SIZE]
        if len(self.choices) <= 1:
            self.remove_item(self.back_to_professions)
        if self.visible and self.available:
            select = discord.ui.Select(
                row=1, placeholder="Select the recipes you can craft",
                min_values=0, max_values=len(self.visible),
                options=[discord.SelectOption(label=name, value=name, description=recipes[name],
                                              default=self.pending.get(name, str(self.owner_id) in self.contacts.get(name, [])))
                         for name in self.visible],
            )
            select.callback = self.choose_recipes
            self.recipe_select = select
            self.add_item(select)
        self.previous.disabled = self.page == 0
        self.next_page.disabled = self.page >= self.last_page
        for button in (self.previous, self.next_page):
            self.remove_item(button)
            if self.last_page:
                self.add_item(button)
        self.add_by_name.disabled = not self.available
        self.save.disabled = not self.pending or not self.available

    def embed(self, status: str = "") -> discord.Embed:
        lines = [
            "Select recipes or choose **Add by Name** to paste a list. Click **Save Changes** to update your listings.",
            "Clear a recipe selection to remove yourself.",
            "The guild directory shows your Discord profile beside the recipes you list.",
        ]
        if self.query:
            lines.append(f"**Search** · {discord.utils.escape_markdown(self.query)}")
            if self.result_count > len(self.visible):
                lines.append(f"Showing {len(self.visible)} of {self.result_count} matches. Try a more specific search.")
        details = []
        if status:
            details.extend(["", status])
        if self.pending:
            details.append(f"**{len(self.pending)} unsaved change(s)**")
        guide = CATALOG[self.profession]["url"]
        details.extend(["", f"[Wowhead profession guide]({guide})"])
        if self.visible:
            budget = (MAX_EMBED_DESCRIPTION - len("\n".join([*lines, "", *details]))) // len(self.visible) - 2
            lines.append("")
            for name in self.visible:
                contacts = self.contacts.get(name, [])
                max_contacts = 140 if len(self.visible) == 1 else 12
                # Budget up to 24 characters per mention, including its separator.
                recipe_length = len(recipe_line(name, []))
                limit = min(max_contacts, max(1, (budget - recipe_length) // 24))
                lines.append(recipe_line(name, contacts, limit=limit))
        else:
            lines.append("No recipes match your search.")
        embed = discord.Embed(
            title=f"{PROFESSION_ICONS[self.profession]} {PANEL_NAMES[self.profession]}",
            description="\n".join([*lines, *details]),
            color=discord.Color.purple(),
        )
        if self.last_page:
            embed.set_footer(text=f"Page {self.page + 1} of {self.last_page + 1}")
        return embed

    async def redraw(self, interaction: discord.Interaction, status: str = ""):
        self.rebuild()
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=self.embed(status), view=self, allowed_mentions=NO_PINGS)
        else:
            await interaction.response.edit_message(embed=self.embed(status), view=self, allowed_mentions=NO_PINGS)
        self.reset_idle_timer(interaction)

    @discord.ui.button(label="Back to Professions", row=2)
    async def back_to_professions(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.pending:
            await self.redraw(interaction, "Save your changes before switching professions.")
            return
        view = ProfessionPickerView(self.guild_id, self.owner_id, self.choices)
        await interaction.response.edit_message(content=view.prompt, embed=None, view=view, allowed_mentions=NO_PINGS)
        self.switch_view(interaction, view)

    async def choose_recipes(self, interaction: discord.Interaction):
        selected = set(self.recipe_select.values)
        for name in self.visible:
            will_list = name in selected
            if will_list == (str(self.owner_id) in self.contacts.get(name, [])):
                self.pending.pop(name, None)
            else:
                self.pending[name] = will_list
        await self.redraw(interaction)

    def stage_recipe_additions(self, names: set[str]) -> None:
        contacts = load_professions(self.guild_id)["recipes"].get(self.profession, {})
        for name in sorted(names):
            if str(self.owner_id) in contacts.get(name, []):
                self.pending.pop(name, None)
            else:
                self.pending[name] = True

    @discord.ui.button(label="Previous", row=3)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.redraw(interaction)

    @discord.ui.button(label="Next", row=3)
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.last_page, self.page + 1)
        await self.redraw(interaction)

    @discord.ui.button(label="Search / Clear", row=2)
    async def search(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RecipeSearchModal(self))

    @discord.ui.button(label="Add by Name", style=discord.ButtonStyle.primary, row=2)
    async def add_by_name(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RecipeListModal(self))

    @discord.ui.button(label="Save Changes", style=discord.ButtonStyle.success, row=2)
    async def save(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            changed = change_recipes(self.guild_id, self.profession, self.owner_id, self.pending)
        except ValueError as error:
            await self.redraw(interaction, str(error))
            return
        self.pending.clear()
        errors = await refresh_professions(interaction.client, interaction.guild, self.profession)
        result = f"Saved {changed} recipe change(s)."
        if errors:
            result += " Some public posts could not refresh. " + " ".join(errors)
        await self.redraw(interaction, result)

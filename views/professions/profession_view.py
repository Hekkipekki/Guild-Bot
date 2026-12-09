import asyncio
from collections import defaultdict
from functools import partial

import discord

from utils.localization import LocalizedModal, LocalizedView, activate_language, tr

from services.professions.profession_service import (
    CATALOG,
    OVERVIEW,
    PANEL_NAMES,
    PROFESSION_GROUPS,
    PROFESSION_NAMES,
    available_professions,
    change_recipe_groups,
    load_professions,
    recipe_line,
    refresh_professions,
)
from services.professions.profession_icons import profession_icon
from services.professions.recipe_matching import match_recipes
from utils.discord_utils import delete_interaction_after
from utils.permissions import can_manage_raid_tools
from views.professions.recipe_match_view import RecipeListModal


PAGE_SIZE = 25
PANEL_IDLE_SECONDS = 30
MAX_EMBED_DESCRIPTION = 4096
NO_PINGS = discord.AllowedMentions.none()
ADMIN_ACCESS_REQUIRED = "Only server admins and authorized raid admins can add recipes for another member."


async def require_recipe_admin(interaction: discord.Interaction) -> bool:
    if can_manage_raid_tools(interaction.user):
        return True
    await interaction.response.send_message(tr(ADMIN_ACCESS_REQUIRED), ephemeral=True, delete_after=PANEL_IDLE_SECONDS)
    return False


class ProfessionPublicView(LocalizedView):
    def __init__(self, key: str):
        super().__init__(timeout=None)
        self.key = key
        open_button = discord.ui.Button(label=tr("Find or List Recipes"), custom_id=f"professions:open:{key}")
        open_button.callback = self.open_recipes
        self.add_item(open_button)
        admin_button = discord.ui.Button(label="Admin", custom_id=f"professions:admin:{key}")
        admin_button.callback = self.open_admin
        self.add_item(admin_button)

    async def check_directory(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id is None:
            return False
        panels = load_professions(interaction.guild_id)["panels"]
        panel = panels.get(self.key)
        message_id_key = "controls_message_id" if self.key == OVERVIEW else "message_id"
        if not panel or panel.get(message_id_key) != interaction.message.id:
            await interaction.response.send_message(tr("This profession directory has been moved or disabled."), ephemeral=True)
            return False
        if not available_professions(panels):
            await interaction.response.send_message(tr("A server admin needs to configure a profession channel first."), ephemeral=True)
            return False
        return True

    async def open_recipes(self, interaction: discord.Interaction):
        if not await self.check_directory(interaction):
            return
        if self.key == OVERVIEW:
            view = ProfessionPickerView(interaction.guild_id, interaction.user.id)
            await interaction.response.send_message(view.prompt, view=view, ephemeral=True, allowed_mentions=NO_PINGS)
        else:
            view = ProfessionRecipeView(interaction.guild_id, interaction.user.id, self.key)
            await interaction.response.send_message(embed=view.embed(), view=view, ephemeral=True, allowed_mentions=NO_PINGS)
        view.reset_idle_timer(interaction)

    async def open_admin(self, interaction: discord.Interaction):
        if not await require_recipe_admin(interaction) or not await self.check_directory(interaction):
            return
        view = ProfessionMemberView(interaction.guild_id, interaction.user.id, self.key)
        await interaction.response.send_message(
            tr("Choose a Discord member to list recipes for."), view=view, ephemeral=True, allowed_mentions=NO_PINGS,
        )
        view.reset_idle_timer(interaction)


class RecipeSearchModal(LocalizedModal, title="Search recipes"):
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


class PrivateProfessionView(LocalizedView):
    def __init__(self, guild_id: int, owner_id: int, *, admin_mode: bool = False):
        super().__init__(timeout=600)
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.admin_mode = admin_mode
        self._message_interaction: discord.Interaction | None = None
        self._idle_task: asyncio.Task | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        activate_language(interaction.guild_id)
        if interaction.user.id != self.owner_id or interaction.guild_id != self.guild_id:
            return False
        if self.admin_mode and not await require_recipe_admin(interaction):
            return False
        if self._idle_task is not None and self._idle_task.done():
            await interaction.response.send_message(
                tr("This panel closed. Open **Find or List Recipes** to continue."), ephemeral=True,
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


class ProfessionMemberView(PrivateProfessionView):
    def __init__(self, guild_id: int, owner_id: int, profession: str):
        super().__init__(guild_id, owner_id, admin_mode=True)
        self.profession = profession

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="Select a Discord member")
    async def select_member(self, interaction: discord.Interaction, select: discord.ui.UserSelect):
        member = select.values[0]
        if member.bot or getattr(getattr(member, "guild", None), "id", None) != self.guild_id:
            await interaction.response.send_message(
                tr("Choose a member of this server who can craft recipes."), ephemeral=True, delete_after=PANEL_IDLE_SECONDS,
            )
            return
        if self.profession == OVERVIEW:
            view = ProfessionPickerView(self.guild_id, self.owner_id, crafter_id=member.id)
            await interaction.response.edit_message(content=view.prompt, view=view, allowed_mentions=NO_PINGS)
        else:
            view = ProfessionRecipeView(self.guild_id, self.owner_id, self.profession, crafter_id=member.id)
            await interaction.response.edit_message(content=None, embed=view.embed(), view=view, allowed_mentions=NO_PINGS)
        self.switch_view(interaction, view)


class ProfessionPickerView(PrivateProfessionView):
    def __init__(self, guild_id: int, owner_id: int, *, crafter_id: int | None = None):
        super().__init__(guild_id, owner_id, admin_mode=crafter_id is not None)
        self.crafter_id = crafter_id
        for key in PROFESSION_GROUPS:
            button = discord.ui.Button(
                label=PROFESSION_NAMES[key], emoji=profession_icon(key),
                style=discord.ButtonStyle.primary, row=0,
            )
            button.callback = partial(self.choose_profession, key)
            self.add_item(button)

    @property
    def prompt(self) -> str:
        if self.admin_mode:
            return tr("Choose a profession to list recipes for {0}.", f"<@{self.crafter_id}>")
        return tr("Choose a profession to find a crafter or list your recipes.")

    async def choose_profession(self, key: str, interaction: discord.Interaction):
        panels = load_professions(self.guild_id)["panels"]
        if OVERVIEW not in panels:
            await interaction.response.edit_message(
                content=tr("This profession directory has been disabled."), view=None,
            )
            return
        view = ProfessionRecipeView(self.guild_id, self.owner_id, key, overview=True, crafter_id=self.crafter_id)
        await interaction.response.edit_message(content=None, embed=view.embed(), view=view, allowed_mentions=NO_PINGS)
        self.switch_view(interaction, view)


class ProfessionRecipeView(PrivateProfessionView):
    def __init__(
        self, guild_id: int, owner_id: int, profession: str, *, overview: bool = False, crafter_id: int | None = None,
    ):
        super().__init__(guild_id, owner_id, admin_mode=crafter_id is not None)
        self.crafter_id = owner_id if crafter_id is None else crafter_id
        self.profession = profession
        self.overview = overview
        self.has_categories = profession in PROFESSION_GROUPS
        self.category = ""
        self.page = 0
        self.query = ""
        self.pending: dict[str, bool] = {}
        self.rebuild()

    def rebuild(self):
        self.clear_items()
        data = load_professions(self.guild_id)
        allowed = available_professions(data["panels"])
        self.recipes = {}
        self.recipe_professions = {}
        self.contacts = {}
        for key in (self.profession, *PROFESSION_GROUPS.get(self.profession, ())):
            if key not in allowed:
                continue
            for name, category in CATALOG[key]["recipes"].items():
                if category in ("General plans", "General patterns"):
                    category = tr("General")
                self.recipes[name] = category
                self.recipe_professions[name] = key
                self.contacts[name] = data["recipes"].get(key, {}).get(name, [])
        self.available = bool(self.recipes)
        self.category_menu = self.has_categories and not (self.category or self.query)
        query = self.query.casefold()
        matches = []
        if not self.category_menu:
            ordered = sorted(self.recipes.items(), key=lambda item: (item[1], item[0].casefold()))
            if query:
                matches = [name for name, category in ordered if query in name.casefold() or query in category.casefold() or query in tr(category).casefold()]
                matches.sort(key=lambda name: name.casefold() != query)
                if not matches:
                    matches = list(match_recipes([self.query], self.recipes)[0].candidates)
            else:
                matches = [name for name, category in ordered if not self.category or self.category == category]
        self.result_count = len(matches)
        self.last_page = 0 if query else max(0, (len(matches) - 1) // PAGE_SIZE)
        self.page = min(self.page, self.last_page)
        start = self.page * PAGE_SIZE
        self.visible = matches[start:start + PAGE_SIZE]
        if self.category_menu:
            categories = dict.fromkeys(self.recipes.values())
            if not PROFESSION_GROUPS[self.profession]:
                categories = sorted(categories, key=lambda category: (category == "Other", category))
            for index, category in enumerate(categories):
                button = discord.ui.Button(label=category, style=discord.ButtonStyle.primary, row=index // 5)
                button.callback = partial(self.choose_category, category)
                self.add_item(button)
            if self.overview:
                self.add_item(self.back_to_professions)
        elif self.has_categories:
            self.add_item(self.back_to_categories)
        self.selectable = [name for name in self.visible if not self.admin_mode or not self.crafter_is_listed(name)]
        if self.selectable:
            select = discord.ui.Select(
                row=0, placeholder=tr("Select recipes to add" if self.admin_mode else "Select the recipes you can craft"),
                min_values=0, max_values=len(self.selectable),
                options=[discord.SelectOption(label=name, value=name, description=tr(self.recipes[name]),
                                              default=self.pending.get(name, self.crafter_is_listed(name)))
                         for name in self.selectable],
            )
            select.callback = self.choose_recipes
            self.recipe_select = select
            self.add_item(select)
        self.previous.disabled = self.page == 0
        self.next_page.disabled = self.page >= self.last_page
        if self.last_page:
            self.add_item(self.previous)
            self.add_item(self.next_page)
        self.search.label = tr("Search / Clear") if self.query else tr("Search Recipes")
        self.search.disabled = not self.available
        self.add_by_name.disabled = not self.available
        self.save.disabled = not self.pending or not self.available
        for button in (self.search, self.add_by_name, self.save):
            self.add_item(button)

    def crafter_is_listed(self, recipe: str) -> bool:
        return str(self.crafter_id) in self.contacts.get(recipe, [])

    def embed(self, status: str = "") -> discord.Embed:
        if self.category_menu:
            lines = [tr("Choose a category or search the entire profession.")]
        elif self.admin_mode:
            lines = [tr("Select recipes to add, then click **Save Changes**.")]
            if self.visible and not self.selectable:
                lines = [tr("This member is already listed for all the recipes shown below.")]
        else:
            lines = [tr("Select the recipes you can craft, then click **Save Changes**."),
                     tr("Clear a recipe selection to remove yourself.")]
        if self.admin_mode:
            lines.insert(0, tr("**Crafter** · {0}", f"<@{self.crafter_id}>"))
        if self.query:
            lines.append(tr("**Search** · {0}", discord.utils.escape_markdown(self.query)))
            if self.result_count > len(self.visible):
                lines.append(tr("Showing {0} of {1} matches. Try a more specific search.", len(self.visible), self.result_count))
        details = []
        if status:
            details.extend(["", status])
        if self.pending:
            details.append(tr("**{0} unsaved change(s)**", len(self.pending)))
        guide = CATALOG[self.profession]["url"]
        details.extend(["", tr("[Wowhead profession guide]({0})", guide)])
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
        elif not self.category_menu:
            lines.append(tr("No recipes match your search."))
        name = tr(PANEL_NAMES[self.profession])
        if self.category and not self.query:
            name = f"{name} · {tr(self.category)}"
        icon = profession_icon(self.profession)
        embed = discord.Embed(
            title=f"{icon} {name}" if isinstance(icon, str) else name,
            description="\n".join([*lines, *details]),
            color=discord.Color.purple(),
        )
        if not isinstance(icon, str):
            embed.set_thumbnail(url=icon.url)
        if self.last_page:
            embed.set_footer(text=tr("Page {0} of {1}", self.page + 1, self.last_page + 1))
        return embed

    async def redraw(self, interaction: discord.Interaction, status: str = ""):
        self.rebuild()
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=self.embed(status), view=self, allowed_mentions=NO_PINGS)
        else:
            await interaction.response.edit_message(embed=self.embed(status), view=self, allowed_mentions=NO_PINGS)
        self.reset_idle_timer(interaction)

    async def choose_category(self, category: str, interaction: discord.Interaction):
        self.category, self.query, self.page = category, "", 0
        await self.redraw(interaction)

    @discord.ui.button(label="Back to Categories", row=4)
    async def back_to_categories(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.category, self.query, self.page = "", "", 0
        await self.redraw(interaction)

    @discord.ui.button(label="Back to Professions", row=4)
    async def back_to_professions(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.pending:
            await self.redraw(interaction, tr("Save your changes before switching professions."))
            return
        view = ProfessionPickerView(self.guild_id, self.owner_id, crafter_id=self.crafter_id if self.admin_mode else None)
        await interaction.response.edit_message(content=view.prompt, embed=None, view=view, allowed_mentions=NO_PINGS)
        self.switch_view(interaction, view)

    async def choose_recipes(self, interaction: discord.Interaction):
        selected = set(self.recipe_select.values)
        for name in self.selectable:
            will_list = name in selected
            if will_list == self.crafter_is_listed(name):
                self.pending.pop(name, None)
            else:
                self.pending[name] = will_list
        await self.redraw(interaction)

    def stage_recipe_additions(self, names: set[str]) -> None:
        directory = load_professions(self.guild_id)["recipes"]
        for name in sorted(names):
            contacts = directory.get(self.recipe_professions[name], {}).get(name, [])
            if str(self.crafter_id) in contacts:
                self.pending.pop(name, None)
            else:
                self.pending[name] = True

    @discord.ui.button(label="Previous", row=1)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.redraw(interaction)

    @discord.ui.button(label="Next", row=1)
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.last_page, self.page + 1)
        await self.redraw(interaction)

    @discord.ui.button(label="Search Recipes", row=4)
    async def search(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RecipeSearchModal(self))

    @discord.ui.button(label="Add by Name", style=discord.ButtonStyle.primary, row=4)
    async def add_by_name(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RecipeListModal(self))

    @discord.ui.button(label="Save Changes", style=discord.ButtonStyle.success, row=4)
    async def save(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.admin_mode and not await require_recipe_admin(interaction):
            return
        await interaction.response.defer()
        changes = defaultdict(dict)
        try:
            for name, selected in self.pending.items():
                if selected or not self.admin_mode:
                    changes[self.recipe_professions[name]][name] = selected
            changed = change_recipe_groups(self.guild_id, self.crafter_id, changes)
        except (KeyError, ValueError):
            self.pending.clear()
            await self.redraw(interaction, tr("The profession directory changed. Select your recipes again."))
            return
        self.pending.clear()
        errors = await refresh_professions(interaction.client, interaction.guild, *changes)
        result = (tr("Saved {0} recipe listing(s) for {1}.", changed, f"<@{self.crafter_id}>")
                  if self.admin_mode else tr("Saved {0} recipe change(s).", changed))
        if errors:
            result += " Some public posts could not refresh. " + " ".join(errors)
        await self.redraw(interaction, result)

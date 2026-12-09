import discord

from services.professions.profession_service import (
    CATALOG,
    CLASS_GUIDES,
    OVERVIEW,
    PANEL_NAMES,
    PROFESSION_NAMES,
    change_recipes,
    load_professions,
    recipe_line,
    refresh_professions,
)
from services.professions.recipe_matching import match_recipes
from views.professions.recipe_match_view import RecipeListModal


PAGE_SIZE = 8
NO_PINGS = discord.AllowedMentions.none()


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
        if not panel or panel.get("message_id") != interaction.message.id:
            await interaction.response.send_message("This profession directory has been moved or disabled.", ephemeral=True)
            return
        choices = [key for key in PROFESSION_NAMES if key in panels]
        if not choices:
            await interaction.response.send_message("A server admin needs to configure a profession channel first.", ephemeral=True)
            return
        profession = choices[0] if self.key == OVERVIEW else self.key
        view = ProfessionRecipeView(interaction.guild_id, interaction.user.id, profession, choices if self.key == OVERVIEW else [profession])
        await interaction.response.send_message(embed=view.embed(), view=view, ephemeral=True, allowed_mentions=NO_PINGS)


class RecipeSearchModal(discord.ui.Modal, title="Search recipes"):
    keyword = discord.ui.TextInput(label="Item name or category", required=False, max_length=80)

    def __init__(self, view):
        super().__init__()
        self.recipe_view = view
        self.keyword.default = view.query

    async def on_submit(self, interaction: discord.Interaction):
        self.recipe_view.query = self.keyword.value.strip()
        self.recipe_view.page = 0
        await self.recipe_view.redraw(interaction)


class ProfessionRecipeView(discord.ui.View):
    def __init__(self, guild_id: int, owner_id: int, profession: str, choices: list[str]):
        super().__init__(timeout=600)
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.profession = profession
        self.choices = choices
        self.page = 0
        self.query = ""
        self.pending: dict[str, bool] = {}
        self.rebuild()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.owner_id and interaction.guild_id == self.guild_id

    def rebuild(self):
        for item in list(self.children):
            if isinstance(item, discord.ui.Select):
                self.remove_item(item)

        data = load_professions(self.guild_id)
        self.contacts = data["recipes"].get(self.profession, {})
        self.available = self.profession in data["panels"]
        recipes = CATALOG[self.profession]["recipes"]
        query = self.query.casefold()
        matches = [name for name, category in sorted(recipes.items(), key=lambda item: (item[1], item[0].casefold()))
                   if query in name.casefold() or query in category.casefold()]
        if query and not matches:
            matches = list(match_recipes([self.query], recipes)[0].candidates)
        self.last_page = max(0, (len(matches) - 1) // PAGE_SIZE)
        start = self.page * PAGE_SIZE
        self.visible = matches[start:start + PAGE_SIZE]
        if len(self.choices) > 1:
            select = discord.ui.Select(
                row=0, placeholder="Choose a profession",
                options=[discord.SelectOption(label=PROFESSION_NAMES[key], value=key, default=key == self.profession)
                         for key in self.choices],
            )
            select.callback = self.choose_profession
            self.profession_select = select
            self.add_item(select)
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
        if self.visible:
            contact_limit = 140 if len(self.visible) == 1 else 12
            lines.extend(["", *(recipe_line(name, self.contacts.get(name, []), limit=contact_limit)
                                for name in self.visible)])
        else:
            lines.append("No recipes match your search.")
        if status:
            lines.extend(["", status])
        if self.pending:
            lines.append(f"**{len(self.pending)} unsaved change(s)**")
        guide = CATALOG[self.profession]["url"]
        lines.extend(["", f"[Wowhead profession guide]({guide}) · [Class gear guides]({CLASS_GUIDES})"])
        embed = discord.Embed(title=PANEL_NAMES[self.profession], description="\n".join(lines), color=discord.Color.purple())
        embed.set_footer(text=f"Page {self.page + 1} of {self.last_page + 1}")
        return embed

    async def redraw(self, interaction: discord.Interaction, status: str = ""):
        self.rebuild()
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=self.embed(status), view=self, allowed_mentions=NO_PINGS)
        else:
            await interaction.response.edit_message(embed=self.embed(status), view=self, allowed_mentions=NO_PINGS)

    async def choose_profession(self, interaction: discord.Interaction):
        target = self.profession_select.values[0]
        if target != self.profession and self.pending:
            await self.redraw(interaction, "Save your changes before switching professions.")
            return
        self.profession, self.query, self.page = target, "", 0
        await self.redraw(interaction)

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

    @discord.ui.button(label="Previous", row=2)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.redraw(interaction)

    @discord.ui.button(label="Next", row=2)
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

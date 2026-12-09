from typing import TYPE_CHECKING

import discord

from utils.localization import LocalizedModal, LocalizedView, activate_language, tr

from services.professions.profession_service import PROFESSION_NAMES
from services.professions.recipe_matching import RecipeMatch, match_recipes, split_recipe_list

if TYPE_CHECKING:
    from views.professions.profession_view import ProfessionRecipeView


_REVIEW_PAGE_SIZE = 4
_BATCH_LIMIT = 24
_SKIP = "__skip__"
_NO_PINGS = discord.AllowedMentions.none()


class RecipeListModal(LocalizedModal, title="Add recipes by name"):
    names = discord.ui.TextInput(
        label=f"Recipe names (up to {_BATCH_LIMIT})",
        style=discord.TextStyle.paragraph,
        placeholder="Paste recipe names, one per line or separated by commas.",
        max_length=2000,
    )

    def __init__(self, recipe_view: "ProfessionRecipeView", text: str = ""):
        super().__init__()
        self.recipe_view = recipe_view
        if text:
            self.names.default = text

    async def on_submit(self, interaction: discord.Interaction):
        if not await self.recipe_view.interaction_check(interaction):
            return
        recipes = self.recipe_view.recipes
        typed = split_recipe_list(self.names.value, recipes)
        if not 1 <= len(typed) <= _BATCH_LIMIT:
            await interaction.response.send_message(
                tr("Enter between 1 and {0} distinct recipe names.", _BATCH_LIMIT), ephemeral=True,
            )
            return
        await interaction.response.defer()
        view = RecipeMatchView(self.recipe_view, self.names.value, match_recipes(typed, recipes))
        await interaction.edit_original_response(embed=view.embed(), view=view, allowed_mentions=_NO_PINGS)
        self.recipe_view.reset_idle_timer(interaction)


class RecipeMatchSelect(discord.ui.Select):
    def __init__(self, match: RecipeMatch, selected: str | None, index: int, row: int):
        super().__init__(
            placeholder=match.typed[:100],
            options=[
                discord.SelectOption(label=name, value=name, default=name == selected)
                for name in match.candidates
            ] + [discord.SelectOption(label=tr("Skip this recipe"), value=_SKIP, default=selected is None)],
            row=row,
        )
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        selected = self.values[0]
        view.selected[self.index] = None if selected == _SKIP else selected
        await view.redraw(interaction)


class RecipeMatchView(LocalizedView):
    def __init__(self, recipe_view: "ProfessionRecipeView", text: str, matches: list[RecipeMatch]):
        super().__init__(timeout=600)
        self.recipe_view = recipe_view
        self.text = text
        self.matches = matches
        self.selected = [match.suggested for match in matches]
        self.page = 0
        self.last_page = (len(matches) - 1) // _REVIEW_PAGE_SIZE
        self.rebuild()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        activate_language(interaction.guild_id)
        return await self.recipe_view.interaction_check(interaction)

    def page_indexes(self) -> range:
        start = self.page * _REVIEW_PAGE_SIZE
        return range(start, min(start + _REVIEW_PAGE_SIZE, len(self.matches)))

    def rebuild(self):
        for item in list(self.children):
            if isinstance(item, RecipeMatchSelect):
                self.remove_item(item)
        for row, index in enumerate(self.page_indexes()):
            match = self.matches[index]
            if match.candidates:
                self.add_item(RecipeMatchSelect(match, self.selected[index], index, row))
        self.previous.disabled = self.page == 0
        self.next_page.disabled = self.page == self.last_page
        self.use_matches.disabled = not any(self.selected)

    def embed(self) -> discord.Embed:
        profession = PROFESSION_NAMES[self.recipe_view.profession]
        lines = [
            tr("Check the suggestions, choose a different match, or skip a recipe. "
            "**Use Matches** adds selections from every page to the pending changes.")
        ]
        if self.recipe_view.admin_mode:
            lines.insert(0, tr("**Crafter** · {0}", f"<@{self.recipe_view.crafter_id}>"))
        for index in self.page_indexes():
            match = self.matches[index]
            typed = discord.utils.escape_markdown(match.typed[:100])
            if self.selected[index]:
                result = discord.utils.escape_markdown(self.selected[index])
            elif match.candidates:
                result = tr("Skipped") if match.suggested else tr("Choose a match or skip")
            else:
                result = tr("No close match. Use **Edit List** to try another name.")
            lines.append(f"**{typed}** → {result}")
        embed = discord.Embed(title=tr("Review recipe matches · {0}", profession),
                              description="\n\n".join(lines), color=discord.Color.purple())
        selected_count = sum(name is not None for name in self.selected)
        embed.set_footer(text=tr("Page {0} of {1} · {2} selected", self.page + 1, self.last_page + 1, selected_count))
        return embed

    async def redraw(self, interaction: discord.Interaction):
        self.rebuild()
        await interaction.response.edit_message(embed=self.embed(), view=self, allowed_mentions=_NO_PINGS)
        self.recipe_view.reset_idle_timer(interaction)

    @discord.ui.button(label="Previous", row=4)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.redraw(interaction)

    @discord.ui.button(label="Next", row=4)
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.last_page, self.page + 1)
        await self.redraw(interaction)

    @discord.ui.button(label="Edit List", row=4)
    async def edit_list(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RecipeListModal(self.recipe_view, self.text))

    @discord.ui.button(label="Back", row=4)
    async def back(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.recipe_view.redraw(interaction)

    @discord.ui.button(label="Use Matches", style=discord.ButtonStyle.primary, row=4)
    async def use_matches(self, interaction: discord.Interaction, button: discord.ui.Button):
        selected = {name for name in self.selected if name is not None}
        self.recipe_view.stage_recipe_additions(selected)
        if self.recipe_view.admin_mode:
            status = (tr("Select recipes to add, then click **Save Changes**.") if self.recipe_view.pending
                      else tr("This member is already listed for the selected recipes."))
        else:
            status = (tr("Click **Save Changes** to update your listings.") if self.recipe_view.pending
                      else tr("You're already listed for the selected recipes."))
        await self.recipe_view.redraw(interaction, status)

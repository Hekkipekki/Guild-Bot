import discord

from data.signup_store import find_message_signup, load_signups
from logic.embed.comp_embed import build_comp_embed
from services.comp.raidforge_export import build_raidforge_comp_url


class PostedCompPreviewButton(discord.ui.Button):
    def __init__(self, raid_id: str):
        super().__init__(label="Comp", row=0, custom_id=f"signup_comp:{raid_id}")
        self.raid_id = raid_id

    async def callback(self, interaction: discord.Interaction):
        signup = find_message_signup(load_signups(interaction.guild_id), self.raid_id) or {}
        comp = signup.get("last_comp_data")
        if not signup.get("comp_message_id") or not comp:
            await interaction.response.send_message("The raid leader hasn't posted a comp yet.", ephemeral=True)
            return

        overview = build_comp_embed(comp)
        link = build_raidforge_comp_url(comp)
        embeds = [overview]
        if link:
            description = f"[Comp]({link}) · Open this roster in RaidForge"
            if len(description) + len(overview) <= 6000 and len(description) <= 4096:
                embeds.insert(0, discord.Embed(description=description, color=overview.color))
            elif len(description) <= 4096:
                await interaction.response.send_message(
                    embed=discord.Embed(description=description, color=overview.color), ephemeral=True,
                )
                await interaction.followup.send(embed=overview, ephemeral=True)
                return
        await interaction.response.send_message(embeds=embeds, ephemeral=True)

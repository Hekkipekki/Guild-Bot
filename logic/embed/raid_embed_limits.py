import discord


def _field_chunks(value: str):
    chunk = ""
    for line in value.splitlines():
        if len(line) > 1024:
            line = f"{line[:1023]}…"
        if chunk and len(chunk) + len(line) + 1 > 1024:
            yield chunk
            chunk = ""
        chunk = f"{chunk}\n{line}" if chunk else line
    yield chunk


def fit_raid_embed_fields(embed: discord.Embed) -> None:
    """Keep long roster fields inside Discord's field and embed limits."""
    fields = embed.fields
    embed.clear_fields()
    remaining = 6000 - len(embed)

    for field in fields:
        for index, value in enumerate(_field_chunks(field.value)):
            name = "\u200b" if index else field.name
            available = remaining - len(name)
            if len(embed.fields) == 25 or available <= 0:
                return

            if len(value) > available:
                cropped = value[:available - 1].rsplit("\n", 1)[0]
                embed.add_field(name=name, value=f"{cropped}…", inline=field.inline)
                return

            embed.add_field(name=name, value=value, inline=field.inline)
            remaining -= len(name) + len(value)

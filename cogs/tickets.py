import io
from datetime import datetime
import discord
from discord import app_commands
from discord.ext import commands


class TicketOpenView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Open Ticket",
        style=discord.ButtonStyle.blurple,
        emoji="🎫",
        custom_id="mbp:open_ticket",
    )
    async def open_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        guild = interaction.guild
        cog = interaction.client.get_cog("tickets")
        config = cog.configs.get(guild.id, {}) if cog else {}

        existing = discord.utils.get(
            guild.text_channels, name=f"ticket-{interaction.user.name.lower()}"
        )
        if existing:
            await interaction.response.send_message(
                f"You already have an open ticket: {existing.mention}",
                ephemeral=True,
            )
            return

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, manage_channels=True
            ),
        }

        staff_role_id = config.get("staff_role_id")
        staff_role = guild.get_role(staff_role_id) if staff_role_id else None
        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            )

        category_id = config.get("category_id")
        category = guild.get_channel(category_id) if category_id else None

        channel = await guild.create_text_channel(
            name=f"ticket-{interaction.user.name.lower()}",
            category=category,
            overwrites=overwrites,
            reason=f"Ticket opened by {interaction.user}",
        )

        embed = discord.Embed(
            title="🎫 Support Ticket",
            description=(
                f"Welcome {interaction.user.mention}!\n"
                "Please describe what you need help with and a staff member will assist you shortly.\n\n"
                "Click **Close Ticket** below when your issue is resolved."
            ),
            color=0xBEBEFE,
        )
        mention_text = (
            f"{interaction.user.mention} {staff_role.mention}"
            if staff_role
            else interaction.user.mention
        )
        await channel.send(
            content=mention_text, embed=embed, view=TicketCloseView()
        )
        await interaction.response.send_message(
            f"✅ Your ticket has been created: {channel.mention}", ephemeral=True
        )


class TicketCloseView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Close Ticket",
        style=discord.ButtonStyle.red,
        emoji="🔒",
        custom_id="mbp:close_ticket",
    )
    async def close_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.send_message(
            "Saving transcript and closing ticket in 5 seconds..."
        )

        guild = interaction.guild
        channel = interaction.channel
        cog = interaction.client.get_cog("tickets")
        config = cog.configs.get(guild.id, {}) if cog else {}

        lines = [
            f"Ticket Transcript: #{channel.name} ({channel.id})",
            f"Closed by: {interaction.user} ({interaction.user.id}) at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC",
            "-" * 50,
        ]
        async for msg in channel.history(limit=500, oldest_first=True):
            timestamp = msg.created_at.strftime("%Y-%m-%d %H:%M:%S")
            content = msg.clean_content or "[Embed/Attachment]"
            lines.append(f"[{timestamp}] {msg.author}: {content}")

        transcript_bytes = io.BytesIO("\n".join(lines).encode("utf-8"))
        transcript_file = discord.File(
            transcript_bytes, filename=f"{channel.name}-transcript.txt"
        )

        log_channel_id = config.get("log_channel_id")
        if log_channel_id:
            log_channel = guild.get_channel(log_channel_id)
            if log_channel:
                embed = discord.Embed(
                    title="📁 Ticket Closed",
                    description=(
                        f"**Ticket:** `{channel.name}`\n"
                        f"**Closed By:** {interaction.user.mention}"
                    ),
                    color=0xBEBEFE,
                )
                await log_channel.send(embed=embed, file=transcript_file)

        await discord.utils.sleep_until(
            discord.utils.utcnow() + discord.utils.timedelta(seconds=5)
        )
        await channel.delete(reason=f"Ticket closed by {interaction.user}")


class Tickets(commands.Cog, name="tickets"):
    def __init__(self, bot) -> None:
        self.bot = bot
        self.configs = {}
        self.bot.add_view(TicketOpenView())
        self.bot.add_view(TicketCloseView())

    @app_commands.command(
        name="ticket_setup",
        description="Configure the staff role, log channel, and category for tickets.",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def ticket_setup(
        self,
        interaction: discord.Interaction,
        staff_role: discord.Role,
        log_channel: discord.TextChannel,
        category: discord.CategoryChannel = None,
    ) -> None:
        self.configs[interaction.guild.id] = {
            "staff_role_id": staff_role.id,
            "log_channel_id": log_channel.id,
            "category_id": category.id if category else None,
        }
        await interaction.response.send_message(
            f"✅ Tickets configured!\n• **Staff Role:** {staff_role.mention}\n• **Logs:** {log_channel.mention}",
            ephemeral=True,
        )

    @app_commands.command(
        name="ticket_panel",
        description="Send the ticket creation panel to the current channel.",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def ticket_panel(
        self,
        interaction: discord.Interaction,
        title: str = "📩 Need Support?",
        description: str = "Click the button below to open a private ticket with our staff team.",
    ) -> None:
        embed = discord.Embed(
            title=title, description=description, color=0xBEBEFE
        )
        await interaction.channel.send(embed=embed, view=TicketOpenView())
        await interaction.response.send_message(
            "✅ Ticket panel posted!", ephemeral=True
        )


async def setup(bot) -> None:
    await bot.add_cog(Tickets(bot))

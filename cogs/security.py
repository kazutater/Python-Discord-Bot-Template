import time
from collections import defaultdict
import discord
from discord import app_commands
from discord.ext import commands


class Security(commands.Cog, name="security"):
    def __init__(self, bot) -> None:
        self.bot = bot
        # Tracks timestamps of destructive actions per user: {(guild_id, user_id): [timestamps]}
        self.action_history = defaultdict(list)
        # Stores trusted role ID and log channel ID per guild in memory
        self.trusted_roles = {}
        self.log_channels = {}

        # Threshold: 2 destructive actions within 15 seconds triggers role strip
        self.max_actions = 2
        self.time_window = 15

    def is_exempt(self, guild: discord.Guild, member: discord.Member) -> bool:
        if member.id == guild.owner_id or member.id == self.bot.user.id:
            return True

        trusted_role_id = self.trusted_roles.get(guild.id)
        if trusted_role_id:
            trusted_role = guild.get_role(trusted_role_id)
            if trusted_role and member.top_role >= trusted_role:
                return True

        return False

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry) -> None:
        watched_actions = {
            discord.AuditLogAction.kick,
            discord.AuditLogAction.ban,
            discord.AuditLogAction.channel_delete,
            discord.AuditLogAction.role_delete,
        }

        if entry.action not in watched_actions or not entry.user:
            return

        guild = entry.guild
        executor = guild.get_member(entry.user.id)
        if not executor or self.is_exempt(guild, executor):
            return

        now = time.time()
        key = (guild.id, executor.id)
        self.action_history[key] = [
            t for t in self.action_history[key] if now - t <= self.time_window
        ]
        self.action_history[key].append(now)

        if len(self.action_history[key]) >= self.max_actions:
            self.action_history[key].clear()
            await self.strip_roles(guild, executor, entry.action.name)

    async def strip_roles(
        self, guild: discord.Guild, member: discord.Member, reason_action: str
    ) -> None:
        removable_roles = [
            r for r in member.roles if not r.is_default() and r < guild.me.top_role
        ]
        try:
            await member.edit(
                roles=[r for r in member.roles if r not in removable_roles],
                reason=f"Security Triggered: Rapid {reason_action}",
            )
            status = "All removable roles stripped."
        except discord.Forbidden:
            status = "Failed to strip roles (check bot role hierarchy)."

        log_channel_id = self.log_channels.get(guild.id)
        if log_channel_id:
            channel = guild.get_channel(log_channel_id)
            if channel:
                embed = discord.Embed(
                    title="🛡️ Security Alert Triggered",
                    description=(
                        f"**User:** {member.mention} (`{member.id}`)\n"
                        f"**Trigger:** Rapid `{reason_action}`\n"
                        f"**Action Taken:** {status}"
                    ),
                    color=discord.Color.red(),
                )
                await channel.send(embed=embed)

    @app_commands.command(
        name="security_trusted_role",
        description="Exempt this role and any role above it in the hierarchy from security triggers.",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def set_trusted_role(
        self, interaction: discord.Interaction, role: discord.Role
    ) -> None:
        if interaction.user.id != interaction.guild.owner_id:
            await interaction.response.send_message(
                "Only the Server Owner can configure the trusted hierarchy role.",
                ephemeral=True,
            )
            return

        self.trusted_roles[interaction.guild.id] = role.id
        await interaction.response.send_message(
            f"✅ Anyone with **{role.name}** or a higher role is now exempt from security triggers.",
            ephemeral=True,
        )

    @app_commands.command(
        name="security_logs",
        description="Set the channel where security alerts will be sent.",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def set_log_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        self.log_channels[interaction.guild.id] = channel.id
        await interaction.response.send_message(
            f"✅ Security alerts will now be posted in {channel.mention}.",
            ephemeral=True,
        )


async def setup(bot) -> None:
    await bot.add_cog(Security(bot))

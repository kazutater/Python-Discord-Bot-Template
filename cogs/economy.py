import sqlite3
import time
from datetime import datetime, timedelta, timezone
import discord
from discord import app_commands
from discord.ext import commands


class Economy(commands.Cog, name="economy"):
    def __init__(self, bot) -> None:
        self.bot = bot
        self.db_path = "mbp_economy.db"
        self.cooldowns = {}
        self.cooldown_seconds = 45
        self.base_reward = 10
        self.currency_name = "MBP Coins"
        self.currency_emoji = "🪙"
        self.init_db()

    def init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    guild_id INTEGER,
                    user_id INTEGER,
                    balance INTEGER DEFAULT 0,
                    streak INTEGER DEFAULT 0,
                    last_active_date TEXT,
                    total_messages INTEGER DEFAULT 0,
                    PRIMARY KEY (guild_id, user_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shop (
                    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    name TEXT,
                    price INTEGER,
                    description TEXT,
                    role_id INTEGER
                )
                """
            )

    def get_multiplier(self, streak: int) -> float:
        return min(1.0 + (max(streak - 1, 0) * 0.10), 3.0)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild:
            return

        guild_id = message.guild.id
        user_id = message.author.id
        now = time.time()
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yesterday_str = (
            datetime.now(timezone.utc) - timedelta(days=1)
        ).strftime("%Y-%m-%d")

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT balance, streak, last_active_date, total_messages FROM users WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()

            if row is None:
                balance, streak, last_date, total_msgs = 0, 1, None, 0
            else:
                balance, streak, last_date, total_msgs = row

            if last_date != today_str:
                if last_date == yesterday_str:
                    streak += 1
                else:
                    streak = 1
                last_date = today_str

            total_msgs += 1

            key = (guild_id, user_id)
            if now - self.cooldowns.get(key, 0) >= self.cooldown_seconds:
                self.cooldowns[key] = now
                multiplier = self.get_multiplier(streak)
                earned = int(round(self.base_reward * multiplier))
                balance += earned

            conn.execute(
                """
                INSERT INTO users (guild_id, user_id, balance, streak, last_active_date, total_messages)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    balance = excluded.balance,
                    streak = excluded.streak,
                    last_active_date = excluded.last_active_date,
                    total_messages = excluded.total_messages
                """,
                (guild_id, user_id, balance, streak, last_date, total_msgs),
            )

    @app_commands.command(
        name="balance",
        description="Check your MBP Coins, daily activity streak, and multiplier.",
    )
    async def balance(
        self, interaction: discord.Interaction, member: discord.Member = None
    ) -> None:
        target = member or interaction.user
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT balance, streak, last_active_date, total_messages FROM users WHERE guild_id = ? AND user_id = ?",
                (interaction.guild.id, target.id),
            ).fetchone()

        if not row:
            bal, streak, last_date, msgs = 0, 0, "Never", 0
        else:
            bal, streak, last_date, msgs = row

        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yesterday_str = (
            datetime.now(timezone.utc) - timedelta(days=1)
        ).strftime("%Y-%m-%d")
        if last_date not in (today_str, yesterday_str):
            streak = 0

        mult = self.get_multiplier(streak)
        embed = discord.Embed(
            title=f"{self.currency_emoji} {target.display_name}'s Activity Stats",
            color=0xBEBEFE,
        )
        embed.add_field(
            name="Balance", value=f"**{bal:,}** {self.currency_name}", inline=True
        )
        embed.add_field(
            name="Daily Streak", value=f"🔥 **{streak} day(s)** ({mult:.1f}x)", inline=True
        )
        embed.add_field(
            name="Tracked Messages", value=f"💬 **{msgs:,}**", inline=True
        )
        await interaction.response.send_message(embed=embed)
    @app_commands.command(
        name="leaderboard",
        description="See the most active members in the server.",
    )
    async def leaderboard(self, interaction: discord.Interaction) -> None:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT user_id, balance, streak, total_messages FROM users WHERE guild_id = ? ORDER BY balance DESC LIMIT 10",
                (interaction.guild.id,),
            ).fetchall()

        if not rows:
            await interaction.response.send_message(
                "No activity recorded yet! Start chatting to earn coins.",
                ephemeral=True,
            )
            return

        lines = []
        for idx, (uid, bal, streak, msgs) in enumerate(rows, start=1):
            lines.append(
                f"**{idx}.** <@{uid}> — {self.currency_emoji} **{bal:,}** | 🔥 `{streak}d` streak (`{msgs}` msgs)"
            )

        embed = discord.Embed(
            title="🏆 MBP Most Active Leaderboard",
            description="\n".join(lines),
            color=0xBEBEFE,
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="shop", description="View items and roles available to buy."
    )
    async def shop(self, interaction: discord.Interaction) -> None:
        with sqlite3.connect(self.db_path) as conn:
            items = conn.execute(
                "SELECT item_id, name, price, description, role_id FROM shop WHERE guild_id = ? ORDER BY price ASC",
                (interaction.guild.id,),
            ).fetchall()

        if not items:
            await interaction.response.send_message(
                "The shop is currently empty! Admins can add items with `/shop_add`.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="🛒 MBP Activity Shop",
            description="Use `/buy <item_id>` to purchase an item.",
            color=0xBEBEFE,
        )
        for item_id, name, price, desc, role_id in items:
            role_note = f"\n*Grants Role:* <@&{role_id}>" if role_id else ""
            embed.add_field(
                name=f"ID `{item_id}` • {name} — {self.currency_emoji} {price:,}",
                value=f"{desc}{role_note}",
                inline=False,
            )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="buy", description="Buy an item from the MBP shop using its ID."
    )
    async def buy(self, interaction: discord.Interaction, item_id: int) -> None:
        with sqlite3.connect(self.db_path) as conn:
            item = conn.execute(
                "SELECT name, price, role_id FROM shop WHERE guild_id = ? AND item_id = ?",
                (interaction.guild.id, item_id),
            ).fetchone()

            if not item:
                await interaction.response.send_message(
                    "❌ Invalid item ID. Check `/shop` first.", ephemeral=True
                )
                return

            name, price, role_id = item
            user_row = conn.execute(
                "SELECT balance FROM users WHERE guild_id = ? AND user_id = ?",
                (interaction.guild.id, interaction.user.id),
            ).fetchone()
            balance = user_row[0] if user_row else 0

            if balance < price:
                await interaction.response.send_message(
                    f"❌ You need **{price:,}** {self.currency_name}, but you only have **{balance:,}**.",
                    ephemeral=True,
                )
                return

            conn.execute(
                "UPDATE users SET balance = balance - ? WHERE guild_id = ? AND user_id = ?",
                (price, interaction.guild.id, interaction.user.id),
            )

        role_msg = ""
        if role_id:
            role = interaction.guild.get_role(role_id)
            if role:
                try:
                    await interaction.user.add_roles(
                        role, reason=f"Purchased {name} from MBP Shop"
                    )
                    role_msg = f" and received the **{role.name}** role"
                except discord.Forbidden:
                    role_msg = " (ask staff to assign the role due to hierarchy permissions)"

        await interaction.response.send_message(
            f"✅ {interaction.user.mention} bought **{name}** for **{price:,}** {self.currency_name}{role_msg}!"
        )

    @app_commands.command(
        name="shop_add", description="Admin: Add a new item or role to the shop."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def shop_add(
        self,
        interaction: discord.Interaction,
        name: str,
        price: int,
        description: str,
        role: discord.Role = None,
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO shop (guild_id, name, price, description, role_id) VALUES (?, ?, ?, ?, ?)",
                (
                    interaction.guild.id,
                    name,
                    price,
                    description,
                    role.id if role else None,
                ),
            )
        await interaction.response.send_message(
            f"✅ Added **{name}** ({price:,} {self.currency_name}) to `/shop`!",
            ephemeral=True,
        )

    @app_commands.command(
        name="shop_remove", description="Admin: Remove an item from the shop."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def shop_remove(
        self, interaction: discord.Interaction, item_id: int
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "DELETE FROM shop WHERE guild_id = ? AND item_id = ?",
                (interaction.guild.id, item_id),
            )
        await interaction.response.send_message(
            f"✅ Removed item ID `{item_id}` from `/shop`.", ephemeral=True
        )

    @app_commands.command(
        name="economy_give",
        description="Admin: Add or remove coins from a member.",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def economy_give(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        amount: int,
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO users (guild_id, user_id, balance, streak, total_messages)
                VALUES (?, ?, ?, 0, 0)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    balance = MAX(0, balance + excluded.balance)
                """,
                (interaction.guild.id, member.id, amount),
            )
        await interaction.response.send_message(
            f"✅ Updated {member.mention}'s balance by **{amount:+,}** {self.currency_name}.",
            ephemeral=True,
        )


async def setup(bot) -> None:
    await bot.add_cog(Economy(bot))

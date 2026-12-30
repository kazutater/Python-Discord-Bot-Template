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

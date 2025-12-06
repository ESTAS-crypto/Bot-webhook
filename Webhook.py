import discord
from discord import app_commands
from discord.ext import commands, tasks
import sqlite3
import json
import aiohttp
import asyncio
from datetime import datetime
from typing import Optional

# ==================== KONFIGURASI ====================
BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"
INTENTS = discord.Intents.default()
INTENTS.message_content = True

bot = commands.Bot(command_prefix="!", intents=INTENTS)
tree = bot.tree

# ==================== DATABASE SETUP ====================
def init_database():
    """Inisialisasi database SQLite"""
    conn = sqlite3.connect('crypto_monitor.db')
    cursor = conn.cursor()
    
    # Tabel user settings
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_settings (
            user_id TEXT PRIMARY KEY,
            use_webhook INTEGER DEFAULT 0,
            webhook_url TEXT,
            created_at TEXT
        )
    ''')
    
    # Tabel coin portfolio
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_coins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            coin_symbol TEXT,
            harga_beli REAL,
            modal REAL,
            jumlah REAL,
            created_at TEXT,
            FOREIGN KEY (user_id) REFERENCES user_settings(user_id)
        )
    ''')
    
    conn.commit()
    conn.close()

# ==================== DATABASE HELPER FUNCTIONS ====================
def get_user_settings(user_id: str):
    """Ambil setting user dari database"""
    conn = sqlite3.connect('crypto_monitor.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM user_settings WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result

def save_user_settings(user_id: str, use_webhook: bool, webhook_url: Optional[str]):
    """Simpan setting user ke database"""
    conn = sqlite3.connect('crypto_monitor.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO user_settings (user_id, use_webhook, webhook_url, created_at)
        VALUES (?, ?, ?, ?)
    ''', (user_id, int(use_webhook), webhook_url, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def add_coin_to_portfolio(user_id: str, coin_symbol: str, harga_beli: float, modal: float):
    """Tambahkan coin ke portfolio user"""
    jumlah = modal / harga_beli
    conn = sqlite3.connect('crypto_monitor.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO user_coins (user_id, coin_symbol, harga_beli, modal, jumlah, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (user_id, coin_symbol.upper(), harga_beli, modal, jumlah, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_user_coins(user_id: str):
    """Ambil semua coin yang dipantau user"""
    conn = sqlite3.connect('crypto_monitor.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM user_coins WHERE user_id = ?', (user_id,))
    results = cursor.fetchall()
    conn.close()
    return results

def delete_user_coin(user_id: str, coin_symbol: str):
    """Hapus coin dari portfolio user"""
    conn = sqlite3.connect('crypto_monitor.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM user_coins WHERE user_id = ? AND coin_symbol = ?', 
                   (user_id, coin_symbol.upper()))
    conn.commit()
    conn.close()

def get_all_monitored_users():
    """Ambil semua user yang memiliki coin untuk dimonitor"""
    conn = sqlite3.connect('crypto_monitor.db')
    cursor = conn.cursor()
    cursor.execute('SELECT DISTINCT user_id FROM user_coins')
    results = cursor.fetchall()
    conn.close()
    return [r[0] for r in results]

# ==================== API HELPER FUNCTIONS ====================
async def get_indodax_price(coin_symbol: str):
    """Ambil harga terkini dari Indodax API"""
    try:
        async with aiohttp.ClientSession() as session:
            # Format: btc_idr, eth_idr, dll
            pair = f"{coin_symbol.lower()}_idr"
            url = f"https://indodax.com/api/ticker/{pair}"
            
            async with session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    return float(data['ticker']['last'])
                else:
                    return None
    except Exception as e:
        print(f"Error fetching price for {coin_symbol}: {e}")
        return None

# ==================== EMBED HELPERS ====================
def create_update_embed(coin_symbol: str, harga_sekarang: float, harga_beli: float, 
                        jumlah: float, profit: float, modal: float):
    """Buat embed cantik untuk update harga"""
    
    # Tentukan warna berdasarkan profit/loss
    color = discord.Color.green() if profit >= 0 else discord.Color.red()
    profit_emoji = "📈" if profit >= 0 else "📉"
    
    embed = discord.Embed(
        title=f"{profit_emoji} {coin_symbol} Update",
        color=color,
        timestamp=datetime.now()
    )
    
    # Format angka dengan pemisah ribuan
    embed.add_field(
        name="💰 Harga Sekarang",
        value=f"Rp {harga_sekarang:,.0f}",
        inline=True
    )
    
    embed.add_field(
        name="🏷️ Harga Beli",
        value=f"Rp {harga_beli:,.0f}",
        inline=True
    )
    
    embed.add_field(
        name="📊 Perubahan",
        value=f"{((harga_sekarang - harga_beli) / harga_beli * 100):.2f}%",
        inline=True
    )
    
    embed.add_field(
        name="🪙 Jumlah Coin",
        value=f"{jumlah:.8f} {coin_symbol}",
        inline=True
    )
    
    embed.add_field(
        name="💵 Modal Awal",
        value=f"Rp {modal:,.0f}",
        inline=True
    )
    
    # Nilai sekarang
    nilai_sekarang = jumlah * harga_sekarang
    embed.add_field(
        name="💎 Nilai Sekarang",
        value=f"Rp {nilai_sekarang:,.0f}",
        inline=True
    )
    
    # Profit/Loss (field besar)
    profit_text = "Profit" if profit >= 0 else "Loss"
    embed.add_field(
        name=f"{'✅' if profit >= 0 else '❌'} {profit_text}",
        value=f"**Rp {abs(profit):,.0f}**",
        inline=False
    )
    
    embed.set_footer(text="Crypto Monitor Bot • Data dari Indodax")
    
    return embed

# ==================== SLASH COMMANDS ====================
@tree.command(name="setup", description="Setup bot untuk pertama kali")
async def setup_command(interaction: discord.Interaction):
    """Command untuk setup awal bot"""
    user_id = str(interaction.user.id)
    
    # Cek apakah user sudah setup
    existing = get_user_settings(user_id)
    if existing:
        await interaction.response.send_message(
            "⚠️ Kamu sudah melakukan setup sebelumnya!\n"
            "Gunakan `/reset` jika ingin mengatur ulang.",
            ephemeral=True
        )
        return
    
    # Kirim pertanyaan webhook
    embed = discord.Embed(
        title="🔧 Setup Bot",
        description="Selamat datang! Mari kita setup bot untuk kamu.",
        color=discord.Color.blue()
    )
    embed.add_field(
        name="Pertanyaan",
        value="Apakah kamu ingin menggunakan **Webhook** untuk menerima laporan?\n\n"
              "✅ **Ya** - Laporan dikirim ke webhook channel\n"
              "❌ **Tidak** - Laporan dikirim via DM ke kamu",
        inline=False
    )
    
    view = SetupView(user_id)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class SetupView(discord.ui.View):
    """View untuk setup webhook"""
    def __init__(self, user_id: str):
        super().__init__(timeout=300)
        self.user_id = user_id
    
    @discord.ui.button(label="Ya, Pakai Webhook", style=discord.ButtonStyle.success)
    async def yes_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = WebhookModal(self.user_id)
        await interaction.response.send_modal(modal)
    
    @discord.ui.button(label="Tidak, Pakai DM", style=discord.ButtonStyle.secondary)
    async def no_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        save_user_settings(self.user_id, False, None)
        await interaction.response.edit_message(
            content="✅ Setup selesai! Kamu akan menerima laporan via DM.\n"
                    "Gunakan `/addcoin` untuk menambahkan coin yang ingin dipantau.",
            embed=None,
            view=None
        )

class WebhookModal(discord.ui.Modal, title="Webhook URL"):
    """Modal untuk input webhook URL"""
    webhook_url = discord.ui.TextInput(
        label="Masukkan Webhook URL",
        placeholder="https://discord.com/api/webhooks/...",
        required=True,
        style=discord.TextStyle.short
    )
    
    def __init__(self, user_id: str):
        super().__init__()
        self.user_id = user_id
    
    async def on_submit(self, interaction: discord.Interaction):
        url = str(self.webhook_url.value)
        
        # Validasi webhook URL
        if not url.startswith("https://discord.com/api/webhooks/"):
            await interaction.response.send_message(
                "❌ URL webhook tidak valid! Harus diawali dengan:\n"
                "`https://discord.com/api/webhooks/...`",
                ephemeral=True
            )
            return
        
        save_user_settings(self.user_id, True, url)
        await interaction.response.send_message(
            "✅ Setup selesai! Kamu akan menerima laporan via webhook.\n"
            "Gunakan `/addcoin` untuk menambahkan coin yang ingin dipantau.",
            ephemeral=True
        )

@tree.command(name="addcoin", description="Tambahkan coin untuk dipantau")
@app_commands.describe(
    coin="Symbol coin (contoh: BTC, ETH, DOGE)",
    harga_beli="Harga beli per coin dalam Rupiah",
    modal="Total modal yang diinvestasikan dalam Rupiah"
)
async def addcoin_command(interaction: discord.Interaction, coin: str, harga_beli: float, modal: float):
    """Command untuk menambahkan coin ke portfolio"""
    user_id = str(interaction.user.id)
    
    # Cek apakah user sudah setup
    settings = get_user_settings(user_id)
    if not settings:
        await interaction.response.send_message(
            "❌ Kamu belum melakukan setup!\n"
            "Gunakan `/setup` terlebih dahulu.",
            ephemeral=True
        )
        return
    
    # Validasi input
    if harga_beli <= 0 or modal <= 0:
        await interaction.response.send_message(
            "❌ Harga beli dan modal harus lebih dari 0!",
            ephemeral=True
        )
        return
    
    # Test API untuk coin ini
    await interaction.response.defer(ephemeral=True)
    
    harga_sekarang = await get_indodax_price(coin)
    if harga_sekarang is None:
        await interaction.followup.send(
            f"❌ Coin `{coin.upper()}` tidak ditemukan di Indodax!\n"
            "Pastikan symbol benar (contoh: BTC, ETH, DOGE)",
            ephemeral=True
        )
        return
    
    # Simpan ke database
    add_coin_to_portfolio(user_id, coin, harga_beli, modal)
    
    jumlah = modal / harga_beli
    
    embed = discord.Embed(
        title="✅ Coin Berhasil Ditambahkan!",
        color=discord.Color.green()
    )
    embed.add_field(name="Coin", value=coin.upper(), inline=True)
    embed.add_field(name="Harga Beli", value=f"Rp {harga_beli:,.0f}", inline=True)
    embed.add_field(name="Modal", value=f"Rp {modal:,.0f}", inline=True)
    embed.add_field(name="Jumlah", value=f"{jumlah:.8f} {coin.upper()}", inline=True)
    embed.add_field(name="Harga Sekarang", value=f"Rp {harga_sekarang:,.0f}", inline=True)
    
    await interaction.followup.send(embed=embed, ephemeral=True)

@tree.command(name="mycoins", description="Lihat daftar coin yang kamu pantau")
async def mycoins_command(interaction: discord.Interaction):
    """Command untuk melihat portfolio"""
    user_id = str(interaction.user.id)
    
    coins = get_user_coins(user_id)
    
    if not coins:
        await interaction.response.send_message(
            "📭 Kamu belum memantau coin apapun.\n"
            "Gunakan `/addcoin` untuk menambahkan coin.",
            ephemeral=True
        )
        return
    
    embed = discord.Embed(
        title="📊 Portfolio Kamu",
        color=discord.Color.blue()
    )
    
    for coin in coins:
        coin_id, user_id, symbol, harga_beli, modal, jumlah, created_at = coin
        embed.add_field(
            name=f"🪙 {symbol}",
            value=f"Harga Beli: Rp {harga_beli:,.0f}\n"
                  f"Modal: Rp {modal:,.0f}\n"
                  f"Jumlah: {jumlah:.8f}",
            inline=True
        )
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

@tree.command(name="removecoin", description="Hapus coin dari pantauan")
@app_commands.describe(coin="Symbol coin yang ingin dihapus")
async def removecoin_command(interaction: discord.Interaction, coin: str):
    """Command untuk menghapus coin dari portfolio"""
    user_id = str(interaction.user.id)
    
    delete_user_coin(user_id, coin)
    
    await interaction.response.send_message(
        f"✅ Coin `{coin.upper()}` berhasil dihapus dari pantauan!",
        ephemeral=True
    )

@tree.command(name="checknow", description="Cek harga semua coin kamu sekarang")
async def checknow_command(interaction: discord.Interaction):
    """Command untuk cek harga manual"""
    user_id = str(interaction.user.id)
    
    await interaction.response.defer(ephemeral=True)
    
    coins = get_user_coins(user_id)
    
    if not coins:
        await interaction.followup.send(
            "📭 Kamu belum memantau coin apapun.",
            ephemeral=True
        )
        return
    
    for coin in coins:
        coin_id, user_id_db, symbol, harga_beli, modal, jumlah, created_at = coin
        
        harga_sekarang = await get_indodax_price(symbol)
        if harga_sekarang:
            profit = (harga_sekarang - harga_beli) * jumlah
            embed = create_update_embed(symbol, harga_sekarang, harga_beli, jumlah, profit, modal)
            await interaction.followup.send(embed=embed, ephemeral=True)
        
        await asyncio.sleep(1)  # Rate limiting

@tree.command(name="reset", description="Reset semua data kamu")
async def reset_command(interaction: discord.Interaction):
    """Command untuk reset data user"""
    view = ConfirmResetView(str(interaction.user.id))
    await interaction.response.send_message(
        "⚠️ **PERINGATAN!** Ini akan menghapus semua data kamu!\n"
        "Apakah kamu yakin?",
        view=view,
        ephemeral=True
    )

class ConfirmResetView(discord.ui.View):
    """View untuk konfirmasi reset"""
    def __init__(self, user_id: str):
        super().__init__(timeout=60)
        self.user_id = user_id
    
    @discord.ui.button(label="Ya, Reset Data", style=discord.ButtonStyle.danger)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        conn = sqlite3.connect('crypto_monitor.db')
        cursor = conn.cursor()
        cursor.execute('DELETE FROM user_settings WHERE user_id = ?', (self.user_id,))
        cursor.execute('DELETE FROM user_coins WHERE user_id = ?', (self.user_id,))
        conn.commit()
        conn.close()
        
        await interaction.response.edit_message(
            content="✅ Semua data kamu berhasil dihapus!",
            view=None
        )
    
    @discord.ui.button(label="Batal", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(
            content="❌ Reset dibatalkan.",
            view=None
        )

# ==================== SCHEDULER/MONITOR ====================
@tasks.loop(minutes=10)  # Ubah sesuai kebutuhan: seconds=30, minutes=5, hours=1
async def monitor_prices():
    """Task untuk monitor harga secara otomatis"""
    print(f"[{datetime.now()}] Monitoring prices...")
    
    users = get_all_monitored_users()
    
    for user_id in users:
        try:
            settings = get_user_settings(user_id)
            if not settings:
                continue
            
            _, use_webhook, webhook_url, _ = settings
            
            coins = get_user_coins(user_id)
            
            for coin in coins:
                coin_id, user_id_db, symbol, harga_beli, modal, jumlah, created_at = coin
                
                harga_sekarang = await get_indodax_price(symbol)
                if harga_sekarang is None:
                    continue
                
                profit = (harga_sekarang - harga_beli) * jumlah
                embed = create_update_embed(symbol, harga_sekarang, harga_beli, jumlah, profit, modal)
                
                # Kirim ke webhook atau DM
                if use_webhook and webhook_url:
                    # Kirim via webhook
                    async with aiohttp.ClientSession() as session:
                        webhook = discord.Webhook.from_url(webhook_url, session=session)
                        await webhook.send(embed=embed)
                else:
                    # Kirim via DM
                    try:
                        user = await bot.fetch_user(int(user_id))
                        await user.send(embed=embed)
                    except Exception as e:
                        print(f"Failed to send DM to {user_id}: {e}")
                
                await asyncio.sleep(2)  # Rate limiting
        
        except Exception as e:
            print(f"Error monitoring user {user_id}: {e}")

# ==================== BOT EVENTS ====================
@bot.event
async def on_ready():
    """Event saat bot siap"""
    init_database()
    await tree.sync()
    
    print(f"✅ Bot logged in as {bot.user}")
    print(f"✅ Database initialized")
    print(f"✅ Commands synced")
    
    # Mulai monitoring
    if not monitor_prices.is_running():
        monitor_prices.start()
        print(f"✅ Price monitoring started (interval: 10 minutes)")

# ==================== RUN BOT ====================
if __name__ == "__main__":
    bot.run(BOT_TOKEN)

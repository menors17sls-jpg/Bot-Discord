import discord
from discord.ext import commands
from discord import app_commands, ui
import io
import datetime
import asyncio
import json
import os

# ---------------------------------------------------------
# CONFIGURACIÓN E ID DE TU SERVIDOR
# ---------------------------------------------------------
GUILD_ID = 1538374238434492416  # ⚠️ Reemplaza con el ID real de tu servidor

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True
intents.moderation = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ---------------------------------------------------------
# SISTEMA DE PERSISTENCIA (JSON)
# ---------------------------------------------------------
CONFIG_FILE = "config.json"

def load_configs():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                # Las claves en JSON son strings, las convertimos a int para los IDs de los servidores
                data = json.load(f)
                return {int(k): v for k, v in data.items()}
        except Exception as e:
            print(f"⚠️ Error al cargar el archivo de configuración: {e}")
    return {}

def save_configs():
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(guild_configs, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"⚠️ Error al guardar el archivo de configuración: {e}")

guild_configs = load_configs()

def get_config(guild_id):
    if guild_id not in guild_configs:
        guild_configs[guild_id] = {
            "ticket_channel": None,
            "ticket_logs_channel": None,
            "ticket_transcripts_channel": None,
            "ticket_categories": ["❓ Dudas", "💬 Preguntas"],
            "logs_sanciones_channel": None,
            "logs_generales_channel": None,
            "welcome_channel": None,
            "welcome_msg": "Bienvenido al discord, espero te diviertas",
            "welcome_img": None,
            "leave_channel": None,
            "leave_msg": "Esperamos verte pronto {user}",
            "auto_role_id": None,
            "boost_channel": None,
            "boost_msg": "{user} Gracias por mejorar {server} 🚀",
            "boost_img": None
        }
        save_configs()
    return guild_configs[guild_id]


# ---------------------------------------------------------
# SISTEMA DE TICKETS (PERSISTENTE Y REUTILIZABLE)
# ---------------------------------------------------------

async def process_ticket_close(interaction: discord.Interaction):
    guild = interaction.guild
    channel = interaction.channel
    config = get_config(guild.id)

    await interaction.response.send_message("🔒 Generando transcript y cerrando ticket en 5 segundos...")

    messages = [msg async for msg in channel.history(limit=500, oldest_first=True)]
    transcript_text = f"--- TRANSCRIPT DE TICKET: #{channel.name} ---\n"
    transcript_text += f"Fecha de Cierre: {datetime.datetime.now().strftime('%d/%m/%Y %H:%M:%S')}\n"
    transcript_text += f"Cerrado por: {interaction.user.name} ({interaction.user.id})\n"
    transcript_text += "=" * 50 + "\n\n"

    for m in messages:
        timestamp = m.created_at.strftime("%d/%m/%Y %H:%M:%S")
        transcript_text += f"[{timestamp}] {m.author.name}: {m.content}\n"
        if m.attachments:
            for att in m.attachments:
                transcript_text += f"  [Adjunto]: {att.url}\n"

    file_data = io.BytesIO(transcript_text.encode("utf-8"))
    file = discord.File(file_data, filename=f"transcript-{channel.name}.txt")

    if config["ticket_transcripts_channel"]:
        t_channel = guild.get_channel(config["ticket_transcripts_channel"])
        if t_channel:
            embed_t = discord.Embed(
                title="📄 Transcript Generado",
                description=f"**Ticket:** #{channel.name}\n**Cerrado por:** {interaction.user.mention}",
                color=discord.Color.blue()
            )
            await t_channel.send(embed=embed_t, file=file)

    if config["ticket_logs_channel"]:
        log_ch = guild.get_channel(config["ticket_logs_channel"])
        if log_ch:
            log_embed = discord.Embed(
                title="🔒 Log de Ticket: Cerrado",
                description=f"El ticket **#{channel.name}** fue cerrado por {interaction.user.mention}.",
                color=discord.Color.red()
            )
            await log_ch.send(embed=log_embed)

    await asyncio.sleep(5)
    await channel.delete()

class TicketActionView(ui.View):
    def __init__(self, user_id=None):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.claimed_by = None

    @ui.button(label="Cerrar Ticket 🔒", style=discord.ButtonStyle.danger, custom_id="persistent_close_ticket_btn")
    async def close_ticket(self, interaction: discord.Interaction, button: ui.Button):
        await process_ticket_close(interaction)

    @ui.button(label="Claim Ticket ✋", style=discord.ButtonStyle.success, custom_id="persistent_claim_ticket_btn")
    async def claim_ticket(self, interaction: discord.Interaction, button: ui.Button):
        if self.claimed_by:
            return await interaction.response.send_message(f"❌ Este ticket ya ha sido reclamado por <@{self.claimed_by}>.", ephemeral=True)

        self.claimed_by = interaction.user.id
        guild = interaction.guild
        channel = interaction.channel

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.owner: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }

        await channel.edit(overwrites=overwrites)
        button.disabled = True
        button.label = "Reclamado ✋"
        await interaction.message.edit(view=self)
        await interaction.response.send_message(f"✋ Ticket reclamado por {interaction.user.mention}.")

class TicketCategorySelect(ui.Select):
    def __init__(self, categories):
        options = [discord.SelectOption(label=cat, value=cat) for cat in categories]
        super().__init__(placeholder="Selecciona el motivo de tu ticket...", options=options, custom_id="persistent_ticket_select")

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_message("⏳ Creando tu ticket, por favor espera...", ephemeral=True)

        guild = interaction.guild
        user = interaction.user
        category_selected = self.values[0]

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }

        channel_name = f"ticket-{user.name}".lower()
        ticket_channel = await guild.create_text_channel(name=channel_name, overwrites=overwrites)

        embed = discord.Embed(
            title=f"🐥 Ticket - {category_selected}",
            description=f"Hola {user.mention}, gracias por contactar con soporte.\nUn miembro del equipo te atenderá en breve.",
            color=discord.Color.yellow()
        )
        embed.set_footer(text=f"Creador ID: {user.id}")
        await ticket_channel.send(embed=embed, view=TicketActionView(user_id=user.id))

        if config := get_config(guild.id):
            if config["ticket_logs_channel"]:
                log_ch = guild.get_channel(config["ticket_logs_channel"])
                if log_ch:
                    log_embed = discord.Embed(
                        title="📩 Log de Ticket: Creado",
                        description=f"El usuario {user.mention} abrió el ticket {ticket_channel.mention} (`{category_selected}`).",
                        color=discord.Color.green()
                    )
                    await log_ch.send(embed=log_embed)

        await interaction.message.edit(view=TicketSelectPanelView(get_config(guild.id)["ticket_categories"]))
        await interaction.edit_original_response(content=f"✅ Tu ticket ha sido creado en {ticket_channel.mention}")

class TicketSelectPanelView(ui.View):
    def __init__(self, categories):
        super().__init__(timeout=None)
        self.add_item(TicketCategorySelect(categories))


# ---------------------------------------------------------
# SELECTORES Y CONTROLES DE SETUP
# ---------------------------------------------------------

class RoleSelectView(ui.View):
    @ui.select(cls=ui.RoleSelect, placeholder="Selecciona el rol para Auto Rol...")
    async def select_role(self, interaction: discord.Interaction, select: ui.RoleSelect):
        config = get_config(interaction.guild_id)
        selected_role = select.values[0]

        if selected_role.position >= interaction.guild.me.top_role.position:
            return await interaction.response.send_message(
                f"⚠️ **Atención**: El rol {selected_role.mention} está por encima o al mismo nivel que el rol de mi bot. "
                f"Debes mover el rol de mi bot por encima de {selected_role.mention} en la lista de roles del servidor para que pueda asignarlo.",
                ephemeral=True
            )

        config["auto_role_id"] = selected_role.id
        save_configs()
        await interaction.response.send_message(f"✅ Auto Rol configurado correctamente con el rol: {selected_role.mention}.", ephemeral=True)

class ChannelSelectView(ui.View):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode

    @ui.select(cls=ui.ChannelSelect, channel_types=[discord.ChannelType.text], placeholder="Selecciona el canal de texto...")
    async def select_channel(self, interaction: discord.Interaction, select: ui.ChannelSelect):
        config = get_config(interaction.guild_id)
        selected_channel = select.values[0]

        if self.mode == "tickets":
            config["ticket_channel"] = selected_channel.id
            await interaction.response.send_message(
                f"✅ Canal principal de tickets establecido en {selected_channel.mention}.",
                view=TicketSetupMainView(),
                ephemeral=True
            )
        elif self.mode == "ticket_logs":
            config["ticket_logs_channel"] = selected_channel.id
            await interaction.response.send_message(f"✅ Logs de tickets asignados a {selected_channel.mention}.", ephemeral=True)
        elif self.mode == "ticket_transcripts":
            config["ticket_transcripts_channel"] = selected_channel.id
            await interaction.response.send_message(f"✅ Canal de **Transcripts** asignado a {selected_channel.mention}.", ephemeral=True)
        elif self.mode == "logs_sanciones":
            config["logs_sanciones_channel"] = selected_channel.id
            await interaction.response.send_message(f"✅ Logs de **Sanciones** asignados a {selected_channel.mention}.", ephemeral=True)
        elif self.mode == "logs_generales":
            config["logs_generales_channel"] = selected_channel.id
            await interaction.response.send_message(f"✅ Logs **Generales** asignados a {selected_channel.mention}.", ephemeral=True)
        elif self.mode == "welcome":
            config["welcome_channel"] = selected_channel.id
            await interaction.response.send_message(f"✅ Canal de Bienvenida asignado a {selected_channel.mention}.", ephemeral=True)
        elif self.mode == "leave":
            config["leave_channel"] = selected_channel.id
            await interaction.response.send_message(f"✅ Canal de Despedida asignado a {selected_channel.mention}.", ephemeral=True)
        elif self.mode == "boost":
            config["boost_channel"] = selected_channel.id
            await interaction.response.send_message(f"✅ Canal de anuncios de Boost asignado a {selected_channel.mention}.", ephemeral=True)

        save_configs()

class ModuleSelect(ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Configurar Tickets", value="tickets", emoji="🎫", description="Paneles, categorías y transcripts"),
            discord.SelectOption(label="Configurar Logs", value="logs", emoji="📜", description="Sanciones y registros generales"),
            discord.SelectOption(label="Configurar Bienvenida / Despedida", value="welcome", emoji="👋", description="Mensajes e imágenes"),
            discord.SelectOption(label="Configurar Auto Rol", value="autorole", emoji="🎭", description="Asignación automática al entrar"),
            discord.SelectOption(label="Configurar Boosts", value="boost", emoji="🚀", description="Anuncios de Server Boost"),
        ]
        super().__init__(placeholder="¿Qué deseas configurar?", options=options)

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "tickets":
            embed = discord.Embed(title="🎫 Configuración de Tickets", color=discord.Color.blue())
            await interaction.response.send_message(embed=embed, view=TicketSetupMainView(), ephemeral=True)
        elif self.values[0] == "logs":
            embed = discord.Embed(title="📜 Configuración de Logs", color=discord.Color.blue())
            await interaction.response.send_message(embed=embed, view=LogsCategoryView(), ephemeral=True)
        elif self.values[0] == "welcome":
            embed = discord.Embed(title="👋 Bienvenidas y Despedidas", color=discord.Color.blue())
            await interaction.response.send_message(embed=embed, view=WelcomeSetupView(), ephemeral=True)
        elif self.values[0] == "autorole":
            embed = discord.Embed(
                title="🎭 Configuración de Auto Rol",
                description="Selecciona el rol predeterminado que se otorgará automáticamente a los nuevos usuarios al unirse.",
                color=discord.Color.blue()
            )
            await interaction.response.send_message(embed=embed, view=RoleSelectView(), ephemeral=True)
        elif self.values[0] == "boost":
            embed = discord.Embed(title="🚀 Configuración de Boosts", color=discord.Color.blue())
            await interaction.response.send_message(embed=embed, view=BoostSetupView(), ephemeral=True)

class SetupView(ui.View):
    def __init__(self):
        super().__init__()
        self.add_item(ModuleSelect())

class AddCategoryModal(ui.Modal, title="Agregar Categoría Personalizada"):
    cat_name = ui.TextInput(label="Nombre de Categoría (con emojis)", placeholder="Ej: 🛠️ Soporte Técnico", required=True)

    async def on_submit(self, interaction: discord.Interaction):
        config = get_config(interaction.guild_id)
        config["ticket_categories"].append(self.cat_name.value)
        save_configs()
        await interaction.response.send_message(f"✅ Categoría **{self.cat_name.value}** añadida correctamente.", ephemeral=True)

class TicketSetupMainView(ui.View):
    @ui.button(label="Asignar Canal Tickets", style=discord.ButtonStyle.primary, emoji="📌")
    async def set_ticket_ch(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal del menú de tickets:", view=ChannelSelectView("tickets"), ephemeral=True)

    @ui.button(label="Agregar Categoría", style=discord.ButtonStyle.secondary, emoji="➕")
    async def add_cat(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(AddCategoryModal())

    @ui.button(label="Canal Logs Tickets", style=discord.ButtonStyle.secondary, emoji="📜")
    async def config_t_logs(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal para logs de tickets:", view=ChannelSelectView("ticket_logs"), ephemeral=True)

    @ui.button(label="Canal Transcripts", style=discord.ButtonStyle.secondary, emoji="📄")
    async def config_transcripts(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal para Transcripts:", view=ChannelSelectView("ticket_transcripts"), ephemeral=True)

    @ui.button(label="Desplegar Panel", style=discord.ButtonStyle.success, emoji="🚀")
    async def deploy_panel(self, interaction: discord.Interaction, button: ui.Button):
        config = get_config(interaction.guild_id)
        ch_id = config["ticket_channel"]
        if not ch_id:
            return await interaction.response.send_message("❌ Primero asigna un canal para los tickets.", ephemeral=True)

        channel = interaction.guild.get_channel(ch_id)
        if not channel:
            return await interaction.response.send_message("❌ El canal guardado ya no existe.", ephemeral=True)

        embed = discord.Embed(
            title="🐥 Centro de Tickets - Piolín",
            description="Selecciona la categoría correspondiente en el menú desplegable para abrir un ticket.",
            color=discord.Color.gold()
        )
        await channel.send(embed=embed, view=TicketSelectPanelView(config["ticket_categories"]))
        await interaction.response.send_message(f"✅ Panel desplegado en {channel.mention}.", ephemeral=True)

class WelcomeSetupView(ui.View):
    @ui.button(label="Canal de Bienvenida", style=discord.ButtonStyle.primary, emoji="👋")
    async def set_welcome_ch(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal de bienvenida:", view=ChannelSelectView("welcome"), ephemeral=True)

    @ui.button(label="Canal de Despedida", style=discord.ButtonStyle.secondary, emoji="🚪")
    async def set_leave_ch(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal de despedida:", view=ChannelSelectView("leave"), ephemeral=True)

class BoostSetupView(ui.View):
    @ui.button(label="Canal Anuncios Boost", style=discord.ButtonStyle.primary, emoji="🚀")
    async def set_boost_ch(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal para anuncios de Boost:", view=ChannelSelectView("boost"), ephemeral=True)

class LogsCategoryView(ui.View):
    @ui.button(label="Canal de Sanciones", style=discord.ButtonStyle.danger, emoji="🔨")
    async def config_sanciones(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal para **Sanciones**:", view=ChannelSelectView("logs_sanciones"), ephemeral=True)

    @ui.button(label="Canal de Logs Generales", style=discord.ButtonStyle.primary, emoji="📁")
    async def config_generales(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Selecciona el canal para **Logs Generales**:", view=ChannelSelectView("logs_generales"), ephemeral=True)


# ---------------------------------------------------------
# COMANDOS DE INFORMACIÓN Y COMANDOS GLOBALES (!status, !67)
# ---------------------------------------------------------

@bot.command(name="status")
async def status_cmd(ctx):
    guild = ctx.guild

    text_channels = len(guild.text_channels)
    voice_channels = len(guild.voice_channels)
    categories = len(guild.categories)

    total_members = guild.member_count
    humans = len([m for m in guild.members if not m.bot])
    bots = len([m for m in guild.members if m.bot])

    embed = discord.Embed(
        title=f"📊 Estado del Servidor — {guild.name}",
        color=discord.Color.gold(),
        timestamp=datetime.datetime.now(datetime.timezone.utc)
    )

    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)

    embed.add_field(name="👑 Dueño", value=f"{guild.owner.mention} (`{guild.owner.id}`)", inline=False)
    embed.add_field(name="👥 Miembros", value=f"Total: `{total_members}`\nUsuarios: `{humans}` | Bots: `{bots}`", inline=True)
    embed.add_field(name="🎭 Roles", value=f"`{len(guild.roles)}` roles", inline=True)
    embed.add_field(name="📁 Canales", value=f"Texto: `{text_channels}` | Voz: `{voice_channels}`\nCategorías: `{categories}`", inline=False)

    embed.set_footer(text=f"ID del Servidor: {guild.id}")
    await ctx.send(embed=embed)

@bot.command(name="67")
async def cmd_67(ctx):
    embed = discord.Embed(
        color=discord.Color.blue()
    )
    embed.set_image(url="https://imgs.search.brave.com/5t9CzrokKz_vbYl3L7FjQ-U6vbL3LhSpf8ZGZPFBraQ/rs:fit:500:0:1:0/g:ce/aHR0cHM6Ly/pLnBp/bmltZy5jb20vb3Jp/Z2luYWxzLzhiL2Nk/LzAzLzhiY2QwM2Y1/ZWZkYjEwOWQwNGQ2/NzM3OTQyMjUxYjAy/LmpwZw")
    await ctx.send(embed=embed)


# ---------------------------------------------------------
# COMANDOS SLASH (/clear, /setup, CONFIGURACIONES)
# ---------------------------------------------------------

@bot.tree.command(name="clear", description="Elimina una cantidad especificada de mensajes en el canal")
@app_commands.checks.has_permissions(manage_messages=True)
async def clear(interaction: discord.Interaction, cantidad: int):
    if cantidad <= 0:
        return await interaction.response.send_message("❌ La cantidad de mensajes debe ser mayor a 0.", ephemeral=True)
    if cantidad > 100:
        return await interaction.response.send_message("❌ Solo puedes borrar hasta 100 mensajes a la vez.", ephemeral=True)

    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=cantidad)

    embed = discord.Embed(
        description=f"🧹 {interaction.user.mention} ha borrado `{len(deleted)}` mensajes.",
        color=discord.Color.blue()
    )
    await interaction.channel.send(embed=embed)
    await interaction.followup.send("✅ Limpieza completada.", ephemeral=True)

@bot.tree.command(name="setup", description="Abre el menú interactivo para configurar el bot")
@app_commands.checks.has_permissions(administrator=True)
async def setup(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)

    embed = discord.Embed(
        title="🛠️ Panel de Configuración del Bot",
        description="Selecciona el módulo que deseas ajustar en el menú desplegable:",
        color=discord.Color.blue()
    )
    await interaction.followup.send(embed=embed, view=SetupView(), ephemeral=True)

@bot.tree.command(name="set_bienvenida", description="Personaliza el mensaje y la imagen de bienvenida")
@app_commands.checks.has_permissions(administrator=True)
async def set_bienvenida(interaction: discord.Interaction, mensaje: str, url_imagen: str = None):
    config = get_config(interaction.guild_id)
    config["welcome_msg"] = mensaje
    if url_imagen:
        config["welcome_img"] = url_imagen
    save_configs()
    await interaction.response.send_message("✅ Mensaje e imagen de bienvenida actualizados.", ephemeral=True)

@bot.tree.command(name="set_despedida", description="Personaliza el mensaje de despedida")
@app_commands.checks.has_permissions(administrator=True)
async def set_despedida(interaction: discord.Interaction, mensaje: str):
    config = get_config(interaction.guild_id)
    config["leave_msg"] = mensaje
    save_configs()
    await interaction.response.send_message("✅ Mensaje de despedida actualizado.", ephemeral=True)

@bot.tree.command(name="set_boost", description="Personaliza el mensaje e imagen de agradecimiento por Server Boost")
@app_commands.checks.has_permissions(administrator=True)
async def set_boost(interaction: discord.Interaction, mensaje: str, url_imagen: str = None):
    config = get_config(interaction.guild_id)
    config["boost_msg"] = mensaje
    if url_imagen:
        config["boost_img"] = url_imagen
    save_configs()
    await interaction.response.send_message("✅ Mensaje de Server Boost actualizado correctamente.", ephemeral=True)


# ---------------------------------------------------------
# SISTEMA DE LOGS GENERALES MEJORADO (CON AUTORÍA)
# ---------------------------------------------------------

@bot.event
async def on_guild_role_create(role):
    config = get_config(role.guild.id)
    if config["logs_generales_channel"]:
        ch = role.guild.get_channel(config["logs_generales_channel"])
        if ch:
            await asyncio.sleep(1.5)
            moderator = "Desconocido"
            async for entry in role.guild.audit_logs(limit=3, action=discord.AuditLogAction.role_create):
                if entry.target.id == role.id:
                    moderator = entry.user.mention
                    break

            embed = discord.Embed(
                title="🎭 Rol Creado",
                description=f"**Rol:** {role.mention} (`{role.id}`)\n**Creado por:** {moderator}",
                color=discord.Color.green(),
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ch.send(embed=embed)

@bot.event
async def on_guild_role_delete(role):
    config = get_config(role.guild.id)
    if config["logs_generales_channel"]:
        ch = role.guild.get_channel(config["logs_generales_channel"])
        if ch:
            await asyncio.sleep(1.5)
            moderator = "Desconocido"
            async for entry in role.guild.audit_logs(limit=3, action=discord.AuditLogAction.role_delete):
                if entry.target.id == role.id:
                    moderator = entry.user.mention
                    break

            embed = discord.Embed(
                title="🗑️ Rol Eliminado",
                description=f"**Rol:** `{role.name}` (`{role.id}`)\n**Eliminado por:** {moderator}",
                color=discord.Color.red(),
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ch.send(embed=embed)

@bot.event
async def on_guild_role_update(before, after):
    config = get_config(after.guild.id)
    if config["logs_generales_channel"]:
        ch = after.guild.get_channel(config["logs_generales_channel"])
        if ch:
            if before.permissions != after.permissions:
                await asyncio.sleep(1.5)
                moderator = "Desconocido"
                async for entry in after.guild.audit_logs(limit=3, action=discord.AuditLogAction.role_update):
                    if entry.target.id == after.id:
                        moderator = entry.user.mention
                        break

                embed = discord.Embed(
                    title="⚙️ Permisos de Rol Modificados",
                    description=f"**Rol:** {after.mention}\n**Modificado por:** {moderator}",
                    color=discord.Color.orange(),
                    timestamp=datetime.datetime.now(datetime.timezone.utc)
                )
                await ch.send(embed=embed)

@bot.event
async def on_guild_channel_create(channel):
    config = get_config(channel.guild.id)
    if config["logs_generales_channel"]:
        ch = channel.guild.get_channel(config["logs_generales_channel"])
        if ch:
            await asyncio.sleep(1.5)
            moderator = "Desconocido"
            async for entry in channel.guild.audit_logs(limit=3, action=discord.AuditLogAction.channel_create):
                if entry.target.id == channel.id:
                    moderator = entry.user.mention
                    break

            embed = discord.Embed(
                title="📁 Canal Creado",
                description=f"**Canal:** {channel.mention} (`{channel.id}`)\n**Creado por:** {moderator}",
                color=discord.Color.green(),
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ch.send(embed=embed)

@bot.event
async def on_guild_channel_delete(channel):
    config = get_config(channel.guild.id)
    if config["logs_generales_channel"]:
        ch = channel.guild.get_channel(config["logs_generales_channel"])
        if ch:
            await asyncio.sleep(1.5)
            moderator = "Desconocido"
            async for entry in channel.guild.audit_logs(limit=3, action=discord.AuditLogAction.channel_delete):
                if entry.target.id == channel.id:
                    moderator = entry.user.mention
                    break

            embed = discord.Embed(
                title="🗑️ Canal Eliminado",
                description=f"**Canal:** `#{channel.name}` (`{channel.id}`)\n**Eliminado por:** {moderator}",
                color=discord.Color.red(),
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ch.send(embed=embed)


# ---------------------------------------------------------
# EVENTOS DE MIEMBROS, BOTS, SANCIONES Y BOOSTS
# ---------------------------------------------------------

@bot.event
async def on_member_join(member):
    config = get_config(member.guild.id)

    if member.bot and config["logs_generales_channel"]:
        log_ch = member.guild.get_channel(config["logs_generales_channel"])
        if log_ch:
            await asyncio.sleep(1.5)
            moderator = "Desconocido"
            async for entry in member.guild.audit_logs(limit=3, action=discord.AuditLogAction.bot_add):
                if entry.target.id == member.id:
                    moderator = entry.user.mention
                    break

            embed_bot = discord.Embed(
                title="🤖 Bot Añadido",
                description=f"**Bot:** {member.mention} (`{member.id}`)\n**Añadido por:** {moderator}",
                color=discord.Color.blue(),
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await log_ch.send(embed=embed_bot)

    if config["auto_role_id"]:
        role = member.guild.get_role(config["auto_role_id"])
        if role:
            try:
                await member.add_roles(role)
            except discord.Forbidden:
                print(f"❌ Error al asignar Auto Rol: El bot no tiene permisos suficientes o el rol {role.name} está por encima del rol del bot.")
                if config["logs_generales_channel"]:
                    log_ch = member.guild.get_channel(config["logs_generales_channel"])
                    if log_ch:
                        embed_err = discord.Embed(
                            title="⚠️ Error de Auto Rol",
                            description=f"No se pudo asignar el rol {role.mention} a {member.mention}. Revisa la jerarquía de roles.",
                            color=discord.Color.red()
                        )
                        await log_ch.send(embed=embed_err)
            except Exception as e:
                print(f"Error asignando rol automático: {e}")

    if config["welcome_channel"]:
        ch = member.guild.get_channel(config["welcome_channel"])
        if ch:
            msg = config["welcome_msg"].replace("{user}", member.mention)
            embed = discord.Embed(description=msg, color=discord.Color.green())
            img_url = config["welcome_img"] if config["welcome_img"] else (member.avatar.url if member.avatar else member.default_avatar.url)
            embed.set_image(url=img_url)
            await ch.send(content=member.mention, embed=embed)

@bot.event
async def on_member_remove(member):
    config = get_config(member.guild.id)

    if config["leave_channel"]:
        ch = member.guild.get_channel(config["leave_channel"])
        if ch:
            msg = config["leave_msg"].replace("{user}", member.name)
            await ch.send(msg)

    if config["logs_sanciones_channel"]:
        await asyncio.sleep(2)
        async for entry in member.guild.audit_logs(limit=3, action=discord.AuditLogAction.kick):
            if entry.target.id == member.id:
                s_ch = member.guild.get_channel(config["logs_sanciones_channel"])
                if s_ch:
                    embed = discord.Embed(
                        title="🥾 Miembro Expulsado",
                        description=f"**Usuario:** {member.mention} (`{member.id}`)\n**Moderador:** {entry.user.mention}\n**Razón:** {entry.reason or 'Sin especificación'}",
                        color=discord.Color.orange(),
                        timestamp=datetime.datetime.now(datetime.timezone.utc)
                    )
                    await s_ch.send(embed=embed)
                break

@bot.event
async def on_member_update(before, after):
    config = get_config(after.guild.id)

    if config["logs_generales_channel"] and before.roles != after.roles:
        ch = after.guild.get_channel(config["logs_generales_channel"])
        if ch:
            added_roles = [r.mention for r in after.roles if r not in before.roles]
            removed_roles = [r.mention for r in before.roles if r not in after.roles]

            await asyncio.sleep(1.5)
            moderator = "Desconocido"
            async for entry in after.guild.audit_logs(limit=3, action=discord.AuditLogAction.member_role_update):
                if entry.target.id == after.id:
                    moderator = entry.user.mention
                    break

            if added_roles:
                embed = discord.Embed(
                    title="🎭 Rol Añadido a Usuario",
                    description=f"**Usuario:** {after.mention}\n**Rol(es) Añadido(s):** {', '.join(added_roles)}\n**Otorgado por:** {moderator}",
                    color=discord.Color.blue(),
                    timestamp=datetime.datetime.now(datetime.timezone.utc)
                )
                await ch.send(embed=embed)

            if removed_roles:
                embed = discord.Embed(
                    title="🎭 Rol Retirado a Usuario",
                    description=f"**Usuario:** {after.mention}\n**Rol(es) Retirado(s):** {', '.join(removed_roles)}\n**Retirado por:** {moderator}",
                    color=discord.Color.orange(),
                    timestamp=datetime.datetime.now(datetime.timezone.utc)
                )
                await ch.send(embed=embed)

    if config["logs_sanciones_channel"]:
        if before.timed_out_until != after.timed_out_until and after.timed_out_until is not None:
            await asyncio.sleep(1.5)
            moderator = "Desconocido"
            async for entry in after.guild.audit_logs(limit=3, action=discord.AuditLogAction.member_update):
                if entry.target.id == after.id:
                    moderator = entry.user.mention
                    break

            s_ch = after.guild.get_channel(config["logs_sanciones_channel"])
            if s_ch:
                embed = discord.Embed(
                    title="🔇 Miembro Aislado / Muteado",
                    description=f"**Usuario:** {after.mention} (`{after.id}`)\n**Moderador:** {moderator}\n**Hasta:** <t:{int(after.timed_out_until.timestamp())}:F>",
                    color=discord.Color.red(),
                    timestamp=datetime.datetime.now(datetime.timezone.utc)
                )
                await s_ch.send(embed=embed)

    if before.premium_since is None and after.premium_since is not None:
        if config["boost_channel"]:
            ch = after.guild.get_channel(config["boost_channel"])
            if ch:
                msg = config["boost_msg"].replace("{user}", after.mention).replace("{server}", after.guild.name)
                embed = discord.Embed(description=msg, color=discord.Color.magenta())
                img_url = config["boost_img"] if config["boost_img"] else (after.avatar.url if after.avatar else after.default_avatar.url)
                embed.set_image(url=img_url)
                await ch.send(content=after.mention, embed=embed)

@bot.event
async def on_member_ban(guild, user):
    config = get_config(guild.id)
    if config["logs_sanciones_channel"]:
        ch = guild.get_channel(config["logs_sanciones_channel"])
        if ch:
            await asyncio.sleep(2)
            reason = "Sin especificación"
            moderator = "Desconocido"
            async for entry in guild.audit_logs(limit=3, action=discord.AuditLogAction.ban):
                if entry.target.id == user.id:
                    reason = entry.reason or reason
                    moderator = entry.user.mention
                    break

            embed = discord.Embed(
                title="🔨 Miembro Baneado",
                description=f"**Usuario:** {user.mention} (`{user.id}`)\n**Moderador:** {moderator}\n**Razón:** {reason}",
                color=discord.Color.dark_red(),
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ch.send(embed=embed)

@bot.event
async def on_member_unban(guild, user):
    config = get_config(guild.id)
    if config["logs_sanciones_channel"]:
        ch = guild.get_channel(config["logs_sanciones_channel"])
        if ch:
            await asyncio.sleep(2)
            moderator = "Desconocido"
            async for entry in guild.audit_logs(limit=3, action=discord.AuditLogAction.unban):
                if entry.target.id == user.id:
                    moderator = entry.user.mention
                    break

            embed = discord.Embed(
                title="🔓 Miembro Desbaneado",
                description=f"**Usuario:** {user.name} (`{user.id}`)\n**Desbaneado por:** {moderator}",
                color=discord.Color.green(),
                timestamp=datetime.datetime.now(datetime.timezone.utc)
            )
            await ch.send(embed=embed)


# ---------------------------------------------------------
# INICIALIZACIÓN
# ---------------------------------------------------------

@bot.event
async def on_ready():
    bot.add_view(TicketActionView())

    guild = discord.Object(id=GUILD_ID)
    bot.tree.copy_global_to(guild=guild)
    await bot.tree.sync(guild=guild)

    print(f"✅ Bot encendido exitosamente como: {bot.user}")
    print(f"✅ Comandos sincronizados en el servidor ID: {GUILD_ID}")

bot.run("MTUzODQzOTcyNzI3MzczODI4MA.GnVRZ6.3v14uFhYXl128KOB0-rL_1JJ-S8rVKoI17XeUI")
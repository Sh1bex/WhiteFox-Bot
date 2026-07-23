#!/usr/bin/env python3
"""
WFAuth Discord Bot - Автономная версия
Автоматически создает все файлы и устанавливает зависимости
"""

import os
import sys
import subprocess
import json
import hashlib
import hmac
from datetime import datetime, timedelta
from typing import Dict, Optional
import asyncio
import threading
import logging

# ============ АВТОУСТАНОВКА ЗАВИСИМОСТЕЙ ============

def install_dependencies():
    """Автоматическая установка необходимых пакетов"""
    required = {
        'discord.py': 'discord.py',
        'Flask': 'flask',
        'python-dotenv': 'python-dotenv',
        'requests': 'requests'
    }
    
    print("📦 Проверка и установка зависимостей...")
    
    for package, import_name in required.items():
        try:
            __import__(import_name.replace('-', '_'))
            print(f"  ✅ {package} уже установлен")
        except ImportError:
            print(f"  ⬇️ Установка {package}...")
            try:
                subprocess.check_call([sys.executable, "-m", "pip", "install", package, "--quiet"])
                print(f"  ✅ {package} установлен")
            except Exception as e:
                print(f"  ❌ Ошибка установки {package}: {e}")
                print(f"  ⚠️ Попробуйте установить вручную: pip install {package}")
    
    print("✅ Все зависимости проверены!\n")

# Установка зависимостей перед импортом
install_dependencies()

# Теперь импортируем
import discord
from discord.ext import commands
from flask import Flask, request, jsonify
from dotenv import load_dotenv

# ============ НАСТРОЙКА ЛОГГИРОВАНИЯ ============

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# ============ КОНСТАНТЫ ============

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, 'data')
DATA_FILE = os.path.join(DATA_DIR, 'bindings.json')
CONFIG_FILE = os.path.join(SCRIPT_DIR, 'config.env')
ENV_FILE = os.path.join(SCRIPT_DIR, '.env')
REQUIREMENTS_FILE = os.path.join(SCRIPT_DIR, 'requirements.txt')

# ============ СОЗДАНИЕ ФАЙЛОВ ============

def create_required_files():
    """Создание всех необходимых файлов и папок"""
    
    logger.info("📁 Создание структуры файлов...")
    
    # Создание папки data
    if not os.path.exists(DATA_DIR):
        os.makedirs(DATA_DIR)
        logger.info(f"  ✅ Создана папка: {DATA_DIR}")
    
    # Создание data/bindings.json
    if not os.path.exists(DATA_FILE):
        default_data = {
            "bindings": {},
            "pending_bindings": {},
            "pending_reauth": {},
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
        }
        with open(DATA_FILE, 'w', encoding='utf-8') as f:
            json.dump(default_data, f, indent=2, ensure_ascii=False)
        logger.info(f"  ✅ Создан файл: {DATA_FILE}")
    
    # Создание .env файла
    if not os.path.exists(ENV_FILE):
        default_env = f"""# WFAuth Discord Bot Configuration
# Created: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

# Токен Discord бота (обязательно)
DISCORD_TOKEN=YOUR_DISCORD_BOT_TOKEN_HERE

# Префикс команд
BOT_PREFIX=!

# Секретный ключ для API (можно оставить как есть)
API_SECRET=your-secret-key-here

# URL API (для обратной связи с плагином)
API_URL=http://localhost:8080/api

# Порт для HTTP сервера
HTTP_PORT=8080

# Хост для HTTP сервера
HTTP_HOST=0.0.0.0
"""
        with open(ENV_FILE, 'w', encoding='utf-8') as f:
            f.write(default_env)
        logger.info(f"  ✅ Создан файл: {ENV_FILE}")
        logger.warning(f"  ⚠️ Не забудьте отредактировать {ENV_FILE} и указать токен бота!")
    
    # Создание requirements.txt (для справки)
    if not os.path.exists(REQUIREMENTS_FILE):
        requirements = """discord.py>=2.3.0
Flask>=2.3.0
python-dotenv>=1.0.0
requests>=2.31.0
"""
        with open(REQUIREMENTS_FILE, 'w', encoding='utf-8') as f:
            f.write(requirements)
        logger.info(f"  ✅ Создан файл: {REQUIREMENTS_FILE}")
    
    logger.info("✅ Структура файлов создана!\n")

# ============ ЗАГРУЗКА КОНФИГУРАЦИИ ============

def load_config():
    """Загрузка конфигурации из .env файла"""
    load_dotenv(ENV_FILE)
    
    config = {
        'DISCORD_TOKEN': os.getenv('DISCORD_TOKEN'),
        'BOT_PREFIX': os.getenv('BOT_PREFIX', '!'),
        'API_SECRET': os.getenv('API_SECRET', 'your-secret-key-here'),
        'API_URL': os.getenv('API_URL', 'http://localhost:8080/api'),
        'HTTP_PORT': int(os.getenv('HTTP_PORT', 8080)),
        'HTTP_HOST': os.getenv('HTTP_HOST', '0.0.0.0')
    }
    
    if not config['DISCORD_TOKEN'] or config['DISCORD_TOKEN'] == 'YOUR_DISCORD_BOT_TOKEN_HERE':
        logger.error("❌ Токен Discord бота не настроен!")
        logger.error("📝 Отредактируйте файл .env и укажите DISCORD_TOKEN")
        logger.error("❗ Бот НЕ БУДЕТ РАБОТАТЬ без корректного токена!")
        return None
    
    return config

# ============ КЛАСС УПРАВЛЕНИЯ ДАННЫМИ ============

class BindingManager:
    def __init__(self, data_file: str):
        self.data_file = data_file
        self.bindings: Dict[str, str] = {}  # player_name -> discord_id
        self.pending_bindings: Dict[str, Dict] = {}  # code -> {player, discord_id, timestamp}
        self.pending_reauth: Dict[str, str] = {}  # player_name -> discord_id
        self.lock = asyncio.Lock()
        self.load_data()

    def load_data(self):
        """Загрузка данных из файла"""
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.bindings = data.get('bindings', {})
                    self.pending_bindings = data.get('pending_bindings', {})
                    self.pending_reauth = data.get('pending_reauth', {})
                    logger.info(f"📂 Загружено {len(self.bindings)} привязок")
            else:
                self.save_data()
        except Exception as e:
            logger.error(f"Ошибка загрузки данных: {e}")
            self.bindings = {}
            self.pending_bindings = {}
            self.pending_reauth = {}

    def save_data(self):
        """Сохранение данных в файл"""
        try:
            data = {
                'bindings': self.bindings,
                'pending_bindings': self.pending_bindings,
                'pending_reauth': self.pending_reauth,
                'updated_at': datetime.now().isoformat()
            }
            with open(self.data_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Ошибка сохранения данных: {e}")

    async def add_binding(self, player_name: str, discord_id: str):
        """Добавление привязки"""
        async with self.lock:
            self.bindings[player_name.lower()] = discord_id
            # Удаляем из ожидающих
            for code, data in list(self.pending_bindings.items()):
                if data['player'].lower() == player_name.lower():
                    del self.pending_bindings[code]
            self.save_data()

    async def remove_binding(self, player_name: str) -> bool:
        """Удаление привязки"""
        async with self.lock:
            key = player_name.lower()
            if key in self.bindings:
                del self.bindings[key]
                self.save_data()
                return True
            return False

    def get_discord_id(self, player_name: str) -> Optional[str]:
        """Получение Discord ID по имени игрока"""
        return self.bindings.get(player_name.lower())

    def is_bound(self, player_name: str) -> bool:
        """Проверка привязан ли игрок"""
        return player_name.lower() in self.bindings

    async def add_pending_binding(self, code: str, player_name: str, discord_id: str):
        """Добавление ожидающей привязки"""
        async with self.lock:
            self.pending_bindings[code] = {
                'player': player_name,
                'discord_id': discord_id,
                'timestamp': datetime.now().isoformat()
            }
            self.save_data()

    async def verify_pending_binding(self, code: str) -> Optional[Dict]:
        """Проверка и получение данных ожидающей привязки"""
        async with self.lock:
            if code in self.pending_bindings:
                data = self.pending_bindings[code]
                timestamp = datetime.fromisoformat(data['timestamp'])
                if datetime.now() - timestamp < timedelta(minutes=5):
                    return data
                else:
                    del self.pending_bindings[code]
                    self.save_data()
            return None

    async def add_pending_reauth(self, player_name: str, discord_id: str):
        """Добавление запроса на повторную авторизацию"""
        async with self.lock:
            self.pending_reauth[player_name.lower()] = discord_id
            self.save_data()

    async def verify_reauth(self, player_name: str, discord_id: str) -> bool:
        """Проверка повторной авторизации"""
        async with self.lock:
            key = player_name.lower()
            if key in self.pending_reauth and self.pending_reauth[key] == discord_id:
                del self.pending_reauth[key]
                self.save_data()
                return True
            return False

    async def clear_expired(self):
        """Очистка просроченных записей"""
        async with self.lock:
            now = datetime.now()
            # Очистка просроченных привязок (5 минут)
            for code, data in list(self.pending_bindings.items()):
                timestamp = datetime.fromisoformat(data['timestamp'])
                if now - timestamp > timedelta(minutes=5):
                    del self.pending_bindings[code]
            
            # Очистка просроченных reauth (10 минут)
            for player, timestamp in list(self.pending_reauth.items()):
                # Если reauth висит больше 10 минут - удаляем
                if isinstance(timestamp, str):
                    try:
                        ts = datetime.fromisoformat(timestamp)
                        if now - ts > timedelta(minutes=10):
                            del self.pending_reauth[player]
                    except:
                        del self.pending_reauth[player]
            
            self.save_data()

# ============ СОЗДАНИЕ БОТА ============

# Создаем необходимые файлы
create_required_files()

# Загружаем конфигурацию
config = load_config()
if not config:
    logger.error("❌ Бот не может запуститься без корректной конфигурации!")
    logger.info("📝 Отредактируйте файл .env и укажите DISCORD_TOKEN")
    sys.exit(1)

# Инициализация Flask
app = Flask(__name__)

# Инициализация менеджера данных
binding_manager = BindingManager(DATA_FILE)

# Инициализация Discord бота
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
bot = commands.Bot(command_prefix=config['BOT_PREFIX'], intents=intents)

# Удаляем стандартную команду help
bot.remove_command('help')

# ============ СОБЫТИЯ DISCORD ============

@bot.event
async def on_ready():
    """Событие при готовности бота"""
    logger.info(f"✅ Бот запущен! Имя: {bot.user.name}")
    logger.info(f"✅ ID: {bot.user.id}")
    logger.info(f"✅ Зарегистрировано команд: {len(bot.commands)}")
    
    await bot.change_presence(
        activity=discord.Game(name=f"{config['BOT_PREFIX']}bind | Привязка аккаунта")
    )
    
    # Запуск очистки просроченных записей
    await clear_expired_task()

@bot.event
async def on_command_error(ctx, error):
    """Обработка ошибок команд"""
    if isinstance(error, commands.CommandNotFound):
        await ctx.send(f"❌ Неизвестная команда. Используйте `{config['BOT_PREFIX']}help` для справки.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ Не хватает аргументов. Используйте `{config['BOT_PREFIX']}help` для справки.")
    else:
        logger.error(f"Ошибка команды: {error}")
        await ctx.send("❌ Произошла ошибка при выполнении команды.")

# ============ КОМАНДЫ DISCORD ============

@bot.command(name='bind')
async def bind_account(ctx, code: str = None):
    """Привязка аккаунта по коду
    Использование: !bind КОД"""
    
    if not code:
        await ctx.send(f"❌ Используйте: `{config['BOT_PREFIX']}bind КОД`\nКод можно получить в Minecraft командой `/discord`")
        return

    # Проверка, не привязан ли уже аккаунт
    for player, discord_id in binding_manager.bindings.items():
        if discord_id == str(ctx.author.id):
            await ctx.send("❌ Ваш Discord аккаунт уже привязан к игроку!")
            return

    # Проверка кода
    binding_data = await binding_manager.verify_pending_binding(code)
    if not binding_data:
        await ctx.send("❌ Неверный или просроченный код!\nПолучите новый код в Minecraft командой `/discord`")
        return

    player_name = binding_data['player']
    discord_id = binding_data['discord_id']

    # Проверка, что это тот же Discord пользователь
    if discord_id is not None and str(ctx.author.id) != discord_id:
        await ctx.send("❌ Этот код был создан для другого пользователя Discord!")
        return

    # Привязка
    await binding_manager.add_binding(player_name, str(ctx.author.id))
    
    # Отправка подтверждения в плагин (опционально)
    try:
        import requests
        api_url = f"{config['API_URL']}/bind/confirm"
        requests.post(api_url, json={
            'player': player_name,
            'discord_id': str(ctx.author.id)
        }, headers={'Authorization': f'Bearer {config["API_SECRET"]}'}, timeout=2)
    except Exception as e:
        logger.warning(f"Не удалось отправить подтверждение в плагин: {e}")

    await ctx.send(f"✅ Аккаунт `{player_name}` успешно привязан к Discord!")
    await ctx.send(f"🎮 Теперь вы можете заходить на сервер.")

@bot.command(name='reauth')
async def reauth_account(ctx):
    """Подтверждение входа после смены IP"""
    
    # Проверка привязки
    player_name = None
    for p, discord_id in binding_manager.bindings.items():
        if discord_id == str(ctx.author.id):
            player_name = p
            break

    if not player_name:
        await ctx.send("❌ Ваш Discord аккаунт не привязан к игроку!")
        return

    # Проверка ожидания подтверждения
    if await binding_manager.verify_reauth(player_name, str(ctx.author.id)):
        await ctx.send(f"✅ Вход для игрока `{player_name}` подтвержден!")
        
        # Отправка подтверждения в плагин
        try:
            import requests
            api_url = f"{config['API_URL']}/reauth/confirm"
            requests.post(api_url, json={
                'player': player_name,
                'discord_id': str(ctx.author.id)
            }, headers={'Authorization': f'Bearer {config["API_SECRET"]}'}, timeout=2)
        except Exception as e:
            logger.warning(f"Не удалось отправить подтверждение reauth: {e}")
    else:
        await ctx.send(f"❌ У вас нет активного запроса на подтверждение входа.")
        await ctx.send(f"Если вы пытаетесь войти на сервер, сначала используйте команду `/reauth` в игре.")

@bot.command(name='unbind')
async def unbind_account(ctx, player_name: str = None):
    """Отвязка аккаунта
    Использование: !unbind [игрок] (только для админов)"""
    
    # Если указан игрок - проверка прав
    if player_name:
        if not ctx.author.guild_permissions.administrator:
            await ctx.send("❌ Только администраторы могут отвязывать чужие аккаунты!")
            return
        
        if await binding_manager.remove_binding(player_name):
            await ctx.send(f"✅ Аккаунт `{player_name}` отвязан!")
        else:
            await ctx.send(f"❌ Игрок `{player_name}` не найден в базе!")
        return

    # Отвязка своего аккаунта
    for player, discord_id in binding_manager.bindings.items():
        if discord_id == str(ctx.author.id):
            await binding_manager.remove_binding(player)
            await ctx.send(f"✅ Ваш аккаунт `{player}` отвязан!")
            return
    
    await ctx.send("❌ Ваш Discord аккаунт не привязан к игроку!")

@bot.command(name='list')
async def list_bindings(ctx):
    """Список всех привязок (только для админов)"""
    
    if not ctx.author.guild_permissions.administrator:
        await ctx.send("❌ Только администраторы могут просматривать список привязок!")
        return

    if not binding_manager.bindings:
        await ctx.send("📋 Нет активных привязок")
        return

    message = "📋 **Список привязок:**\n```"
    for player, discord_id in binding_manager.bindings.items():
        try:
            user = await bot.fetch_user(int(discord_id))
            username = user.name if user else discord_id
            message += f"\n{player} → {username}"
        except:
            message += f"\n{player} → {discord_id}"
    message += "\n```"
    
    if len(message) > 2000:
        message = "📋 **Список привязок слишком длинный!** Используйте команду в личных сообщениях."
    
    await ctx.send(message)

@bot.command(name='stats')
async def stats_command(ctx):
    """Статистика бота (только для админов)"""
    
    if not ctx.author.guild_permissions.administrator:
        await ctx.send("❌ Только администраторы могут просматривать статистику!")
        return
    
    stats = {
        'Всего привязок': len(binding_manager.bindings),
        'Ожидающих привязку': len(binding_manager.pending_bindings),
        'Ожидающих reauth': len(binding_manager.pending_reauth),
        'Активных команд': len(bot.commands)
    }
    
    message = "📊 **Статистика бота:**\n```"
    for key, value in stats.items():
        message += f"\n{key}: {value}"
    message += "\n```"
    
    await ctx.send(message)

@bot.command(name='help')
async def help_command(ctx):
    """Помощь по командам"""
    help_text = f"""
**🤖 WFAuth Discord Bot**

**Команды:**
`{config['BOT_PREFIX']}bind <код>` - Привязать аккаунт Minecraft к Discord
`{config['BOT_PREFIX']}reauth` - Подтвердить вход после смены IP
`{config['BOT_PREFIX']}unbind` - Отвязать свой аккаунт
`{config['BOT_PREFIX']}unbind <игрок>` - Отвязать аккаунт игрока (админ)
`{config['BOT_PREFIX']}list` - Список всех привязок (админ)
`{config['BOT_PREFIX']}stats` - Статистика бота (админ)
`{config['BOT_PREFIX']}help` - Показать эту справку

**Как привязать аккаунт:**
1. В игре введите `/discord`
2. Скопируйте полученный код
3. В Discord напишите `{config['BOT_PREFIX']}bind КОД`

**Как подтвердить вход:**
1. При входе на сервер с новым IP вы получите сообщение
2. В игре введите `/reauth`
3. В Discord напишите `{config['BOT_PREFIX']}reauth`

**Проблемы?** Обратитесь к администратору.
"""
    await ctx.send(help_text)

async def clear_expired_task():
    """Задача очистки просроченных записей"""
    while True:
        await asyncio.sleep(300)  # каждые 5 минут
        await binding_manager.clear_expired()
        logger.debug("🧹 Очистка просроченных записей выполнена")

# ============ HTTP API (FLASK) ============

@app.route('/api/bind/request', methods=['POST'])
def bind_request():
    """Получение запроса на привязку от плагина"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data'}), 400
        
        player = data.get('player')
        code = data.get('code')
        
        if not player or not code:
            return jsonify({'error': 'Missing player or code'}), 400

        # Сохраняем код для ожидания
        asyncio.run_coroutine_threadsafe(
            binding_manager.add_pending_binding(code, player, None),
            bot.loop
        )
        
        logger.info(f"📥 Запрос привязки: {player} -> {code}")
        return jsonify({'status': 'ok'}), 200
    except Exception as e:
        logger.error(f"Ошибка в bind_request: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/check/<player_name>', methods=['GET'])
def check_auth(player_name):
    """Проверка подтверждения входа от плагина"""
    try:
        # Проверка привязки
        if not binding_manager.is_bound(player_name):
            return 'false', 200
        
        # Проверка ожидания повторной авторизации
        if binding_manager.pending_reauth.get(player_name.lower()):
            return 'false', 200
        
        return 'true', 200
    except Exception as e:
        logger.error(f"Ошибка в check_auth: {e}")
        return 'false', 500

@app.route('/api/reauth/request', methods=['POST'])
def reauth_request():
    """Запрос на повторную авторизацию от плагина"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data'}), 400
        
        player = data.get('player')
        
        if not player:
            return jsonify({'error': 'Missing player'}), 400

        # Проверка привязки
        discord_id = binding_manager.get_discord_id(player)
        if not discord_id:
            return jsonify({'error': 'Player not bound'}), 404

        # Сохраняем запрос на повторную авторизацию
        asyncio.run_coroutine_threadsafe(
            binding_manager.add_pending_reauth(player, discord_id),
            bot.loop
        )
        
        # Отправляем уведомление в Discord
        asyncio.run_coroutine_threadsafe(
            notify_reauth(discord_id, player),
            bot.loop
        )
        
        logger.info(f"📨 Запрос reauth: {player} -> {discord_id}")
        return jsonify({'status': 'ok'}), 200
    except Exception as e:
        logger.error(f"Ошибка в reauth_request: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/unbind', methods=['POST'])
def unbind_request():
    """Отвязка аккаунта от плагина"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data'}), 400
        
        player = data.get('player')
        
        if not player:
            return jsonify({'error': 'Missing player'}), 400

        # Удаление привязки
        result = asyncio.run_coroutine_threadsafe(
            binding_manager.remove_binding(player),
            bot.loop
        ).result()
        
        if result:
            logger.info(f"🗑️ Отвязка: {player}")
            return jsonify({'status': 'ok'}), 200
        else:
            return jsonify({'error': 'Player not found'}), 404
    except Exception as e:
        logger.error(f"Ошибка в unbind_request: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/bind/confirm', methods=['POST'])
def bind_confirm():
    """Подтверждение привязки из Discord бота"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data'}), 400
        
        player = data.get('player')
        discord_id = data.get('discord_id')
        
        if not player or not discord_id:
            return jsonify({'error': 'Missing player or discord_id'}), 400
        
        # Проверяем, что есть ожидающая привязка
        for code, bind_data in binding_manager.pending_bindings.items():
            if bind_data['player'].lower() == player.lower():
                asyncio.run_coroutine_threadsafe(
                    binding_manager.add_binding(player, discord_id),
                    bot.loop
                )
                logger.info(f"✅ Подтверждена привязка: {player} -> {discord_id}")
                return jsonify({'status': 'ok'}), 200
        
        return jsonify({'error': 'No pending binding found'}), 404
    except Exception as e:
        logger.error(f"Ошибка в bind_confirm: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/reauth/confirm', methods=['POST'])
def reauth_confirm():
    """Подтверждение повторной авторизации из Discord бота"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data'}), 400
        
        player = data.get('player')
        discord_id = data.get('discord_id')
        
        if not player or not discord_id:
            return jsonify({'error': 'Missing player or discord_id'}), 400
        
        # Проверяем, что есть ожидающий reauth
        if player.lower() in binding_manager.pending_reauth:
            result = asyncio.run_coroutine_threadsafe(
                binding_manager.verify_reauth(player, discord_id),
                bot.loop
            ).result()
            
            if result:
                logger.info(f"✅ Подтвержден reauth: {player} -> {discord_id}")
                return jsonify({'status': 'ok'}), 200
        
        return jsonify({'error': 'No pending reauth found'}), 404
    except Exception as e:
        logger.error(f"Ошибка в reauth_confirm: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/health', methods=['GET'])
def health_check():
    """Проверка здоровья сервиса"""
    return jsonify({
        'status': 'healthy',
        'bindings': len(binding_manager.bindings),
        'pending_bindings': len(binding_manager.pending_bindings),
        'pending_reauth': len(binding_manager.pending_reauth),
        'timestamp': datetime.now().isoformat()
    }), 200

@app.route('/', methods=['GET'])
def index():
    """Главная страница"""
    return jsonify({
        'service': 'WFAuth Discord Bot',
        'version': '1.0.0',
        'status': 'running',
        'endpoints': {
            '/health': 'GET - Health check',
            '/api/bind/request': 'POST - Request binding',
            '/api/bind/confirm': 'POST - Confirm binding',
            '/api/check/<player>': 'GET - Check auth status',
            '/api/reauth/request': 'POST - Request reauth',
            '/api/reauth/confirm': 'POST - Confirm reauth',
            '/api/unbind': 'POST - Unbind player'
        }
    }), 200

async def notify_reauth(discord_id: str, player_name: str):
    """Уведомление пользователя о запросе повторной авторизации"""
    try:
        user = await bot.fetch_user(int(discord_id))
        embed = discord.Embed(
            title="🔐 Требуется подтверждение входа",
            description=f"Игрок: **{player_name}**",
            color=0xFFA500,
            timestamp=datetime.now()
        )
        embed.add_field(
            name="Действие",
            value=f"Если это вы, напишите команду `{config['BOT_PREFIX']}reauth` в этом чате.",
            inline=False
        )
        embed.add_field(
            name="⚠️ Внимание!",
            value="Если это не вы - немедленно свяжитесь с администратором!",
            inline=False
        )
        await user.send(embed=embed)
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления reauth {discord_id}: {e}")

# ============ ЗАПУСК ============

def run_flask():
    """Запуск Flask сервера в отдельном потоке"""
    app.run(
        host=config['HTTP_HOST'],
        port=config['HTTP_PORT'],
        debug=False,
        use_reloader=False
    )

if __name__ == '__main__':
    print("""
    ╔══════════════════════════════════════════════════╗
    ║     WFAuth Discord Bot v1.0.0                   ║
    ║     Автоматическая установка и настройка        ║
    ╚══════════════════════════════════════════════════╝
    """)
    
    # Запуск Flask в отдельном потоке
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    logger.info(f"🌐 HTTP сервер запущен на http://{config['HTTP_HOST']}:{config['HTTP_PORT']}")
    
    # Запуск Discord бота
    try:
        bot.run(config['DISCORD_TOKEN'])
    except discord.LoginFailure:
        logger.error("❌ Ошибка авторизации! Проверьте токен в файле .env")
    except Exception as e:
        logger.error(f"❌ Ошибка запуска бота: {e}")
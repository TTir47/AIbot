"""
Telegram бот на GigaChat (Сбер)
Полностью бесплатно, работает в РФ без VPN
"""

import os
import logging
import asyncio
from datetime import datetime
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
    CallbackQueryHandler
)
import requests
import uuid

# ==================== НАСТРОЙКИ ====================

# Токен Telegram бота (получите у @BotFather)
TELEGRAM_TOKEN = "8646163544:AAGvVKEUKy9x8avoKb3Lp-nUGUZKz6mAJaE"

# ===================================================
# НАСТРОЙКИ ДЛЯ GIGACHAT
# ===================================================

# GigaChat (от Сбера - бесплатно для физлиц)
GIGACHAT_AUTH_KEY = "MDE5Y2RkMDAtYmEwMi03NTk1LWI4YmItZjliYTNkM2VlNTZkOmRiYmZjYjUxLWEyMWMtNGJmYi1iYjgwLWJiOWQyMzg4ZjNkZA=="  # Ваш ключ GigaChat

# ===================================================

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Доступные модели (только GigaChat)
MODELS = {
    'gigachat': '🇷🇺 GigaChat (Сбер, бесплатно)'
}

# Системные промпты
SYSTEM_PROMPTS = {
    'default': "Ты — полезный ассистент. Отвечай подробно и точно на русском языке.",
    'creative': "Ты — креативный помощник. Отвечай развернуто, с воображением и творческим подходом. Используй метафоры и интересные сравнения.",
    'concise': "Ты — помощник, который дает краткие и точные ответы по существу. Без лишних деталей и воды."
}

# Хранилище пользователей
user_modes = {}
user_histories = {}

def get_user_history(user_id):
    """Получить историю сообщений пользователя"""
    if user_id not in user_histories:
        user_histories[user_id] = []
    return user_histories[user_id]

def add_to_history(user_id, role, content):
    """Добавить сообщение в историю"""
    history = get_user_history(user_id)
    history.append({"role": role, "content": content})
    if len(history) > 20:
        user_histories[user_id] = history[-20:]

# ==================== GIGACHAT ====================

async def get_gigachat_response(user_message: str, system_prompt: str) -> Optional[str]:
    """Запрос к GigaChat (Сбер)"""
    try:
        # Получаем токен доступа
        auth_headers = {
            "Authorization": f"Basic {GIGACHAT_AUTH_KEY}",
            "RqUID": str(uuid.uuid4()),
            "Content-Type": "application/x-www-form-urlencoded"
        }

        logger.info("Получение токена GigaChat...")

        token_response = requests.post(
            "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
            headers=auth_headers,
            data="scope=GIGACHAT_API_PERS",
            verify=False,  # Для работы с самоподписанным сертификатом
            timeout=30
        )

        if token_response.status_code != 200:
            logger.error(f"GigaChat token error: {token_response.status_code} - {token_response.text}")
            return None

        token_data = token_response.json()
        access_token = token_data.get("access_token")

        if not access_token:
            logger.error("Не удалось получить access_token")
            return None

        logger.info("Токен GigaChat получен успешно")

        # Отправляем запрос к GigaChat
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": "GigaChat",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ],
            "temperature": 0.7,
            "max_tokens": 2000
        }

        logger.info("Отправка запроса к GigaChat API...")

        response = requests.post(
            "https://gigachat.devices.sberbank.ru/api/v1/chat/completions",
            headers=headers,
            json=payload,
            verify=False,
            timeout=60
        )

        if response.status_code == 200:
            result = response.json()
            answer = result.get("choices", [{}])[0].get("message", {}).get("content", "")
            logger.info("Ответ от GigaChat получен успешно")
            return answer

        logger.error(f"GigaChat API error: {response.status_code} - {response.text}")
        return None

    except requests.exceptions.Timeout:
        logger.error("Timeout при запросе к GigaChat")
        return None
    except requests.exceptions.ConnectionError:
        logger.error("Connection error при запросе к GigaChat")
        return None
    except Exception as e:
        logger.error(f"GigaChat exception: {e}")
        return None

async def get_ai_response(user_id: int, user_message: str) -> str:
    """Получение ответа от GigaChat"""
    mode = user_modes.get(user_id, 'default')
    system_prompt = SYSTEM_PROMPTS.get(mode, SYSTEM_PROMPTS['default'])

    # Добавляем историю для контекста
    history = get_user_history(user_id)
    context = ""
    for msg in history[-5:]:  # Последние 5 сообщений
        role = "Пользователь" if msg["role"] == "user" else "Ассистент"
        context += f"{role}: {msg['content']}\n"

    full_message = f"{context}\nПользователь: {user_message}" if context else user_message

    logger.info(f"Обработка запроса от пользователя {user_id}, режим: {mode}")

    # Получаем ответ от GigaChat
    response = await get_gigachat_response(full_message, system_prompt)

    # Если GigaChat недоступен
    if not response:
        error_msg = "GigaChat временно недоступен"
        logger.error(error_msg)
        raise Exception(error_msg)

    # Сохраняем в историю
    add_to_history(user_id, "user", user_message)
    add_to_history(user_id, "assistant", response)

    return response

# ==================== ОБРАБОТЧИКИ КОМАНД ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    welcome_text = (
        f"👋 **Привет, {user.first_name}!**\n\n"
        "Я бот на базе **GigaChat** от Сбера!\n\n"
        "🇷🇺 **Что я умею:**\n"
        "• Отвечать на любые вопросы\n"
        "• Помогать с учебными заданиями\n"
        "• Писать и объяснять код\n"
        "• Общаться на русском языке\n\n"
        "💰 **Полностью бесплатно!**\n\n"
        "🔧 **Команды:**\n"
        "/mode — выбрать стиль ответов\n"
        "/clear — очистить историю\n"
        "/stats — статистика\n\n"
        "Просто отправьте мне сообщение, и я отвечу!"
    )

    keyboard = [
        [
            InlineKeyboardButton("🎭 Выбрать стиль", callback_data="menu_mode"),
            InlineKeyboardButton("📊 Статистика", callback_data="menu_stats")
        ],
        [
            InlineKeyboardButton("❓ Помощь", callback_data="menu_help")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        welcome_text,
        parse_mode='Markdown',
        reply_markup=reply_markup
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /help"""
    help_text = (
        "📋 **Помощь по командам**\n\n"
        "/start — начать работу\n"
        "/mode — выбрать стиль ответов\n"
        "/clear — очистить историю диалога\n"
        "/stats — статистика диалога\n\n"
        "**Стили ответов:**\n"
        "• Обычный — сбалансированные ответы\n"
        "• Креативный — творческий подход\n"
        "• Краткий — только суть\n\n"
        "**Примеры запросов:**\n"
        "• 'Объясни теорию относительности'\n"
        "• 'Напиши функцию на Python'\n"
        "• 'Переведи на английский: привет'\n"
        "• 'Придумай тост на свадьбу'"
    )
    await update.message.reply_text(help_text, parse_mode='Markdown')

async def mode_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Выбор стиля"""
    keyboard = [
        [InlineKeyboardButton("📝 Обычный", callback_data="mode_default")],
        [InlineKeyboardButton("🎨 Креативный", callback_data="mode_creative")],
        [InlineKeyboardButton("✂️ Краткий", callback_data="mode_concise")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    user_id = update.effective_user.id
    current_mode = user_modes.get(user_id, 'default')
    mode_names = {'default': 'Обычный', 'creative': 'Креативный', 'concise': 'Краткий'}

    # Показываем описание стилей
    mode_description = (
        "📝 **Обычный** — сбалансированные ответы, подробно и по делу\n"
        "🎨 **Креативный** — творческий подход, метафоры, воображение\n"
        "✂️ **Краткий** — только суть, минимум слов"
    )

    await update.message.reply_text(
        f"🎭 **Выберите стиль ответов**\n\n"
        f"Текущий: **{mode_names[current_mode]}**\n\n"
        f"{mode_description}",
        parse_mode='Markdown',
        reply_markup=reply_markup
    )

async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Очистка истории"""
    user_id = update.effective_user.id
    user_histories[user_id] = []
    await update.message.reply_text("✅ История диалога очищена!")

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Статистика"""
    user_id = update.effective_user.id
    history = get_user_history(user_id)

    user_msgs = sum(1 for msg in history if msg["role"] == "user")
    bot_msgs = sum(1 for msg in history if msg["role"] == "assistant")

    current_mode = user_modes.get(user_id, 'default')
    mode_names = {'default': 'Обычный', 'creative': 'Креативный', 'concise': 'Краткий'}

    await update.message.reply_text(
        f"📊 **Статистика диалога**\n\n"
        f"🎭 Стиль: **{mode_names[current_mode]}**\n"
        f"📝 Всего сообщений: **{len(history)}**\n"
        f"   • Ваших: **{user_msgs}**\n"
        f"   • Моих: **{bot_msgs}**",
        parse_mode='Markdown'
    )

# ==================== CALLBACK ====================

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик callback-запросов"""
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    data = query.data

    if data.startswith('mode_'):
        mode_id = data.replace('mode_', '')
        user_modes[user_id] = mode_id
        mode_names = {'default': 'Обычный', 'creative': 'Креативный', 'concise': 'Краткий'}

        # Показываем описание выбранного стиля
        style_descriptions = {
            'default': '📝 **Обычный стиль**: ответы будут подробными, сбалансированными и информативными.',
            'creative': '🎨 **Креативный стиль**: ответы будут творческими, с метафорами и нестандартным подходом.',
            'concise': '✂️ **Краткий стиль**: ответы будут максимально краткими, только по существу.'
        }

        # Возвращаемся в главное меню
        keyboard = [
            [
                InlineKeyboardButton("🎭 Выбрать стиль", callback_data="menu_mode"),
                InlineKeyboardButton("📊 Статистика", callback_data="menu_stats")
            ],
            [
                InlineKeyboardButton("❓ Помощь", callback_data="menu_help")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            f"✅ Стиль изменен на: **{mode_names[mode_id]}**\n\n"
            f"{style_descriptions[mode_id]}\n\n"
            f"Теперь вы можете отправлять сообщения!",
            parse_mode='Markdown',
            reply_markup=reply_markup
        )

    elif data == 'menu_mode':
        keyboard = [
            [InlineKeyboardButton("📝 Обычный", callback_data="mode_default")],
            [InlineKeyboardButton("🎨 Креативный", callback_data="mode_creative")],
            [InlineKeyboardButton("✂️ Краткий", callback_data="mode_concise")],
            [InlineKeyboardButton("🔙 Назад", callback_data="back_to_main")]
        ]

        await query.edit_message_text(
            "🎭 **Выберите стиль ответов**\n\n"
            "📝 **Обычный** — сбалансированные ответы\n"
            "🎨 **Креативный** — творческий подход\n"
            "✂️ **Краткий** — только суть",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == 'menu_stats':
        history = get_user_history(user_id)
        user_msgs = sum(1 for msg in history if msg["role"] == "user")
        bot_msgs = sum(1 for msg in history if msg["role"] == "assistant")

        current_mode = user_modes.get(user_id, 'default')
        mode_names = {'default': 'Обычный', 'creative': 'Креативный', 'concise': 'Краткий'}

        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="back_to_main")]]

        await query.edit_message_text(
            f"📊 **Статистика диалога**\n\n"
            f"🎭 Стиль: **{mode_names[current_mode]}**\n"
            f"📝 Всего сообщений: **{len(history)}**\n"
            f"   • Ваших: **{user_msgs}**\n"
            f"   • Моих: **{bot_msgs}**",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == 'menu_help':
        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="back_to_main")]]

        await query.edit_message_text(
            "📋 **Быстрая помощь**\n\n"
            "/start — начать работу\n"
            "/mode — выбрать стиль\n"
            "/clear — очистить историю\n"
            "/stats — статистика\n\n"
            "Просто отправьте сообщение!",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == 'back_to_main':
        # Возвращаемся в главное меню
        keyboard = [
            [
                InlineKeyboardButton("🎭 Выбрать стиль", callback_data="menu_mode"),
                InlineKeyboardButton("📊 Статистика", callback_data="menu_stats")
            ],
            [
                InlineKeyboardButton("❓ Помощь", callback_data="menu_help")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            "👋 **Главное меню**\n\n"
            "Я бот на базе **GigaChat** от Сбера!\n\n"
            "Выберите действие или просто отправьте сообщение!",
            parse_mode='Markdown',
            reply_markup=reply_markup
        )

# ==================== ОБРАБОТЧИК СООБЩЕНИЙ ====================

async def process_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка текстовых сообщений"""
    user_id = update.effective_user.id
    user_message = update.message.text

    # Показываем индикатор печати
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

    try:
        response = await get_ai_response(user_id, user_message)

        # Отправляем ответ (разбиваем если слишком длинный)
        if len(response) > 4096:
            for x in range(0, len(response), 4096):
                await update.message.reply_text(response[x:x+4096])
        else:
            await update.message.reply_text(response)

    except Exception as e:
        logger.error(f"Error: {e}")
        await update.message.reply_text(
            "❌ **Ошибка**. GigaChat временно недоступен.\n\n"
            "Попробуйте позже или проверьте настройки API ключа.\n"
            f"Детали: {str(e)[:100]}",
            parse_mode='Markdown'
        )

# ==================== ЗАПУСК ====================

def main():
    print("=" * 60)
    print("🇷🇺 ЗАПУСК БОТА НА GIGACHAT")
    print("=" * 60)
    print("\n✅ Модель: GigaChat (Сбер)")
    print("✅ Ключ: настроен")
    print("\n📝 Бот готов к работе!")
    print("=" * 60)

    # Создаем приложение
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    # Команды
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("mode", mode_command))
    application.add_handler(CommandHandler("clear", clear_command))
    application.add_handler(CommandHandler("stats", stats_command))

    # Callback
    application.add_handler(CallbackQueryHandler(handle_callback))

    # Сообщения
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, process_text))

    print("✅ Бот запущен! Нажмите Ctrl+C для остановки")
    print("=" * 60)

    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
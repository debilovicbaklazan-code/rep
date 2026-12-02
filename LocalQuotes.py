# -*- coding: utf-8 -*-
# Name: LocalQuotes
# Version: 1.0
#
# Локальная замена модулю Quotes (@vsecoder_m).
# Делает то же самое (.q — цитата реального сообщения, .fq — фейковая
# цитата в формате "@user текст -r @user2 текст2"), но рисует картинку
# прямо на устройстве через Pillow, без обращения к какому-либо
# внешнему серверу/API. Поэтому не может "зависнуть" или перестать
# работать из-за чужого сломанного бэкенда.

import io
import hashlib
import logging
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFont

from .. import loader, utils

logger = logging.getLogger(__name__)

PALETTE = ["#A98BFF", "#45D6C2", "#E68AB5", "#79B7F0", "#E6AD65", "#8BCB91"]
DEFAULT_BG = "#192936"
TEXT_COLOR = "#F2F4F7"


@loader.tds
class LocalQuotesMod(loader.Module):
    """Рисует цитаты (настоящие и фейковые) локально, без внешнего API."""

    strings = {
        "name": "LocalQuotes",
        "no_reply": "<b>[Quotes]</b> Нет реплая на сообщение",
        "args_error": "<b>[Quotes]</b> Не удалось разобрать аргументы: <code>{}</code>",
        "too_many": "<b>[Quotes]</b> Максимум {} сообщений за раз",
        "rendering": "🖌 Рисую цитату...",
    }

    async def client_ready(self, client, db):
        self.client = client
        self.db = db
        self.settings = self.get_settings()

    def get_settings(self, force: bool = False) -> dict:
        settings: dict = self.db.get("LocalQuotes", "settings", {})
        if not settings or force:
            settings = {"bg_color": DEFAULT_BG, "max_messages": 8}
            self.db.set("LocalQuotes", "settings", settings)
        return settings

    # ------------------------------------------------------------------
    # Команды
    # ------------------------------------------------------------------

    @loader.command()
    async def q(self, message):
        """[количество] - Создать цитату из реального сообщения (в реплае)"""
        reply = await message.get_reply_message()
        if not reply:
            await utils.answer(message, self.strings["no_reply"])
            return

        raw_args = utils.get_args_raw(message).strip()
        count = int(raw_args) if raw_args.isdigit() else 1
        count = max(1, min(count, self.settings["max_messages"]))

        status = await utils.answer(message, self.strings["rendering"])

        messages = [reply]
        if count > 1:
            try:
                async for msg in self.client.iter_messages(
                    message.chat_id,
                    limit=count - 1,
                    offset_id=reply.id,
                    add_offset=1,
                    reverse=True,
                ):
                    messages.append(msg)
            except Exception:
                logger.exception("LocalQuotes: iter_messages failed")

        bubbles = []
        for msg in messages:
            try:
                user = await msg.get_sender()
            except Exception:
                user = None
            bubbles.append((user, self._message_label(msg)))

        await self._finish(message, status, bubbles)

    @loader.command()
    async def fq(self, message):
        """<@user текст> -r <@user2 текст2> ... - Создать фейковую цитату"""
        args_raw = utils.get_args_raw(message)
        if not args_raw:
            await utils.answer(message, self.strings["args_error"].format(""))
            return

        parts = [p.strip() for p in args_raw.split(" -r ") if p.strip()]
        if not parts:
            await utils.answer(message, self.strings["args_error"].format(args_raw))
            return

        if len(parts) > self.settings["max_messages"]:
            await utils.answer(
                message, self.strings["too_many"].format(self.settings["max_messages"])
            )
            return

        status = await utils.answer(message, self.strings["rendering"])

        bubbles = []
        for part in parts:
            chunks = part.split(" ", 1)
            if len(chunks) < 2 or not chunks[0] or not chunks[1]:
                await status.delete()
                await utils.answer(message, self.strings["args_error"].format(part))
                return

            name, text = chunks
            try:
                user = await self.client.get_entity(
                    int(name) if name.lstrip("-").isdigit() else name
                )
            except Exception as e:
                await status.delete()
                await utils.answer(
                    message, f"<b>[Quotes]</b> Не удалось найти {name}: {e}"
                )
                return

            bubbles.append((user, text[:1000]))

        await self._finish(message, status, bubbles)

    @loader.command()
    async def qset(self, message):
        """<bg_color/max_messages> <значение> - Настройки LocalQuotes"""
        args = utils.get_args_raw(message).split(maxsplit=1)

        if not args:
            await utils.answer(
                message,
                "<b>[Quotes]</b> Настройки:\n"
                f"Фон (<code>bg_color</code>): {self.settings['bg_color']}\n"
                f"Макс. сообщений (<code>max_messages</code>): {self.settings['max_messages']}",
            )
            return

        if args[0] == "reset":
            self.settings = self.get_settings(True)
            await utils.answer(message, "<b>[Quotes]</b> Настройки сброшены")
            return

        if len(args) < 2:
            await utils.answer(message, "<b>[Quotes]</b> Недостаточно аргументов")
            return

        key, value = args[0], args[1]

        if key == "bg_color":
            self.settings["bg_color"] = value
        elif key == "max_messages":
            if not value.isdigit():
                await utils.answer(message, "<b>[Quotes]</b> Ожидалось число")
                return
            self.settings["max_messages"] = int(value)
        else:
            await utils.answer(message, "<b>[Quotes]</b> Неизвестный параметр")
            return

        self.db.set("LocalQuotes", "settings", self.settings)
        await utils.answer(message, f"<b>[Quotes]</b> {key} = {value}")

    # ------------------------------------------------------------------
    # Внутренняя логика
    # ------------------------------------------------------------------

    async def _finish(self, message, status, bubbles: List[Tuple[object, str]]):
        try:
            sticker = await self._render(bubbles)
            await self.client.send_file(
                message.chat_id, sticker, force_document=False
            )
            await status.delete()
        except Exception as e:
            logger.exception("LocalQuotes render/send error")
            await utils.answer(status, f"<b>[Quotes]</b> Ошибка: {e}")

    def _message_label(self, msg) -> str:
        """Текстовое представление сообщения (медиа заменяется подписью)."""
        try:
            if msg.photo:
                return "📷 Фото"
            if msg.sticker:
                emoji = getattr(getattr(msg, "file", None), "emoji", "") or ""
                return f"{emoji} Стикер".strip()
            if msg.video_note:
                return "📹 Видеосообщение"
            if msg.video:
                return "📹 Видео"
            if msg.gif:
                return "🖼 GIF"
            if msg.voice:
                return "🎤 Голосовое сообщение"
            if msg.audio:
                return "🎧 Аудио"
            if msg.poll:
                return "📊 Опрос"
            if msg.geo:
                return "📍 Геолокация"
            if msg.contact:
                return "👤 Контакт"
            if msg.document and not msg.photo:
                name = getattr(getattr(msg, "file", None), "name", None) or "Файл"
                return f"💾 {name}"
        except Exception:
            pass

        return msg.raw_text or msg.message or " "

    def _font(self, size, bold=False):
        paths = [
            "/system/fonts/Roboto-Bold.ttf" if bold else "/system/fonts/Roboto-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
        for path in paths:
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
        return ImageFont.load_default()

    def _color(self, user) -> str:
        try:
            color = getattr(user, "color", None)
            value = getattr(color, "color", None)
            if value is not None:
                return PALETTE[int(value) % len(PALETTE)]
        except Exception:
            pass

        uid = getattr(user, "id", 0) or 0
        number = int(hashlib.md5(str(uid).encode()).hexdigest(), 16)
        return PALETTE[number % len(PALETTE)]

    def _display_name(self, user) -> str:
        if user is None:
            return "Unknown"

        name = (
            getattr(user, "first_name", None)
            or getattr(user, "title", None)
            or getattr(user, "username", None)
            or "User"
        )
        last = getattr(user, "last_name", None)
        if last:
            name += " " + last
        return name

    async def _avatar(self, user) -> Image.Image:
        avatar = None
        if user is not None:
            try:
                data = io.BytesIO()
                await self.client.download_profile_photo(user, file=data)
                data.seek(0)
                avatar = Image.open(data).convert("RGBA").resize((48, 48))
            except Exception:
                avatar = None

        if avatar is None:
            avatar = Image.new("RGBA", (48, 48), "#526477")

        mask = Image.new("L", (48, 48), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 48, 48), fill=255)
        avatar.putalpha(mask)
        return avatar

    def _wrap(self, draw, text, font, max_width):
        result = []
        current = ""

        for word in text.split():
            test = (current + " " + word).strip()

            if draw.textbbox((0, 0), test, font=font)[2] <= max_width:
                current = test
            else:
                if current:
                    result.append(current)
                current = word

        if current:
            result.append(current)

        return result or [" "]

    async def _render(self, bubbles: List[Tuple[object, str]]) -> io.BytesIO:
        font_name = self._font(22, True)
        font_text = self._font(21)

        temp = Image.new("RGBA", (512, 512))
        draw = ImageDraw.Draw(temp)

        prepared = []
        total_height = 25

        for user, text in bubbles:
            name = self._display_name(user)
            lines = self._wrap(draw, text, font_text, 330)
            bubble_height = 60 + len(lines) * 29
            prepared.append((user, name, lines, bubble_height))
            total_height += bubble_height + 18

        height = max(120, total_height)
        image = Image.new("RGBA", (512, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)

        bg_color = self.settings.get("bg_color", DEFAULT_BG)

        y = 12
        for user, name, lines, bubble_height in prepared:
            avatar = await self._avatar(user)
            image.alpha_composite(avatar, (18, y + 5))

            left, right = 78, 494
            bottom = y + bubble_height

            draw.rounded_rectangle((left, y, right, bottom), radius=25, fill=bg_color)
            draw.text(
                (left + 20, y + 12),
                name[:40],
                font=font_name,
                fill=self._color(user),
            )

            text_y = y + 48
            for line in lines:
                draw.text((left + 20, text_y), line, font=font_text, fill=TEXT_COLOR)
                text_y += 29

            y += bubble_height + 18

        # Если итог вышел выше квадрата стикера — пропорционально уменьшаем,
        # как это делает Telegram со стикерами.
        image.thumbnail((512, 2048), Image.Resampling.LANCZOS)

        output = io.BytesIO()
        image.save(output, format="WEBP", quality=95, method=6)
        output.seek(0)
        output.name = "quote.webp"

        return output

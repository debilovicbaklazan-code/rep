# -*- coding: utf-8 -*-
# Name: FakeMessages
# Version: 1.1

import io
import re
import hashlib
import logging

from PIL import Image, ImageDraw, ImageFont
from .. import loader, utils

logger = logging.getLogger(__name__)


@loader.tds
class FakeMessages(loader.Module):
    """Telegram chat bubble generator."""

    strings = {"name": "FakeMessages"}

    def _font(self, size, bold=False):
        paths = [
            "/system/fonts/Roboto-Bold.ttf" if bold
            else "/system/fonts/Roboto-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]

        for path in paths:
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass

        return ImageFont.load_default()

    def _color(self, user):
        palette = [
            "#A98BFF", "#45D6C2", "#E68AB5",
            "#79B7F0", "#E6AD65", "#8BCB91"
        ]

        try:
            color = getattr(user, "color", None)
            value = getattr(color, "color", None)
            if value is not None:
                return palette[int(value) % len(palette)]
        except Exception:
            pass

        number = int(
            hashlib.md5(str(user.id).encode()).hexdigest(), 16
        )
        return palette[number % len(palette)]

    async def _avatar(self, user):
        try:
            data = io.BytesIO()
            await self.client.download_profile_photo(user, file=data)
            data.seek(0)

            avatar = Image.open(data).convert("RGBA")
            avatar = avatar.resize((48, 48))

            mask = Image.new("L", (48, 48), 0)
            ImageDraw.Draw(mask).ellipse(
                (0, 0, 48, 48), fill=255
            )
            avatar.putalpha(mask)
            return avatar

        except Exception:
            avatar = Image.new(
                "RGBA", (48, 48), "#526477"
            )
            ImageDraw.Draw(avatar).ellipse(
                (0, 0, 48, 48), fill="#526477"
            )
            return avatar

    def _wrap(self, draw, text, font, max_width):
        result = []
        current = ""

        for word in text.split():
            test = (current + " " + word).strip()

            if draw.textbbox(
                (0, 0), test, font=font
            )[2] <= max_width:
                current = test
            else:
                if current:
                    result.append(current)
                current = word

        if current:
            result.append(current)

        return result or [" "]

    async def _render(self, messages):
        font_name = self._font(22, True)
        font_text = self._font(21)

        temp = Image.new("RGBA", (512, 512))
        draw = ImageDraw.Draw(temp)

        prepared = []
        total_height = 25

        for user, text in messages:
            name = user.first_name or user.username or "User"

            if user.last_name:
                name += " " + user.last_name

            lines = self._wrap(
                draw, text, font_text, 330
            )

            bubble_height = 60 + len(lines) * 29

            prepared.append(
                (user, name, lines, bubble_height)
            )

            total_height += bubble_height + 18

        height = min(512, max(120, total_height))

        image = Image.new(
            "RGBA", (512, height), (0, 0, 0, 0)
        )
        draw = ImageDraw.Draw(image)

        y = 12

        for user, name, lines, bubble_height in prepared:
            if y + bubble_height > height:
                break

            avatar = await self._avatar(user)
            image.alpha_composite(avatar, (18, y + 5))

            left = 78
            right = 494
            bottom = y + bubble_height

            draw.rounded_rectangle(
                (left, y, right, bottom),
                radius=25,
                fill="#192936"
            )

            draw.text(
                (left + 20, y + 12),
                name[:40],
                font=font_name,
                fill=self._color(user)
            )

            text_y = y + 48

            for line in lines:
                draw.text(
                    (left + 20, text_y),
                    line,
                    font=font_text,
                    fill="#F2F4F7"
                )
                text_y += 29

            y += bubble_height + 18

        image.thumbnail(
            (512, 512), Image.Resampling.LANCZOS
        )

        output = io.BytesIO()
        image.save(
            output, format="WEBP",
            quality=95, method=6
        )
        output.seek(0)
        output.name = "fake_messages.webp"

        return output

    @loader.command()
    async def fq(self, message):
        """Create chat bubbles: .fq @username text; @username2 text"""

        args = utils.get_args_raw(message)

        if not args:
            await utils.answer(
                message,
                "Использование:\n"
                ".fq @username Привет\n"
                ".fq @username Привет; @username2 Как дела?"
            )
            return

        parts = [
            part.strip()
            for part in args.split(";")
            if part.strip()
        ]

        if not parts or len(parts) > 8:
            await utils.answer(
                message,
                "Можно добавить от 1 до 8 сообщений."
            )
            return

        status = await utils.answer(
            message, "Создаю изображение..."
        )

        messages = []

        for part in parts:
            match = re.match(
                r"^(@[A-Za-z0-9_]{3,})\s+(.+)$",
                part, re.S
            )

            if not match:
                await utils.answer(
                    status,
                    "Неверный формат.\n"
                    "Пример: @username Привет"
                )
                return

            username = match.group(1)
            text = match.group(2).strip()

            try:
                user = await self.client.get_entity(
                    username
                )
                messages.append((user, text[:500]))

            except Exception as e:
                await utils.answer(
                    status,
                    f"Не удалось найти {username}: {e}"
                )
                return

        try:
            sticker = await self._render(messages)

            await self.client.send_file(
                message.chat_id,
                sticker,
                force_document=False
            )

            await status.delete()

        except Exception as e:
            logger.exception("FakeMessages error")
            await utils.answer(
                status, f"Ошибка: {e}"
            )

# meta developer: @palko
# scope: hikka_only
# scope: hikka_min 1.3.0
# requires: pillow

import io
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from .. import loader, utils

OMSK_TZ = timezone(timedelta(hours=6), name="OMST")

# Цвета ников как в Telegram Dark
TG_NAME_COLORS = [
    "#A695E7",  # сиреневый (как на 1-м сообщении)
    "#6EC9CB",  # бирюзовый (как на 2-м сообщении)
    "#E17076",  # кораллово-красный
    "#7BC862",  # зелёный
    "#E5A64E",  # янтарный
    "#65AADD",  # голубой
    "#EE7AAE",  # розовый
]

FONT_URLS = {
    "regular": [
        "https://github.com/googlefonts/roboto/raw/main/src/hinted/Roboto-Regular.ttf",
        "https://raw.githubusercontent.com/google/fonts/main/ofl/inter/Inter%5Bopsz%2Cwght%5D.ttf",
    ],
    "bold": [
        "https://github.com/googlefonts/roboto/raw/main/src/hinted/Roboto-Medium.ttf",
        "https://github.com/googlefonts/roboto/raw/main/src/hinted/Roboto-Bold.ttf",
    ],
}


@loader.tds
class FakeDialogMod(loader.Module):
    """Генерирует фейковые пузыри Telegram с аватарками, цветными никами, временем и диалогом на нескольких людей"""

    strings = {
        "name": "FakeDialog",
        "cfg_bg": "Стиль фона: tg (фиолетовый градиент как на примере), dark (тёмный), transparent (прозрачный стикер)",
        "cfg_show_time": "Показывать время в правом нижнем углу пузыря (по умолчанию True)",
        "cfg_show_tail": "Рисовать хвостик у пузыря как в Telegram (по умолчанию True)",
        "no_args": (
            "<b>[FakeDialog]</b> Передай реплики для диалога (каждая с новой строки или через <code>|</code>).\n\n"
            "<b>Форматы строк:</b>\n"
            "• <code>@username: текст</code> — подтянет имя и аватарку юзера\n"
            "• <code>Имя: текст</code> — сделает пузырь с цветным ником и аватаркой по первой букве\n"
            "• <code>Имя [14:25]: текст</code> — укажет своё время в пузыре\n"
            "• <code>Имя &gt; Кому | Цитата: текст</code> — добавит блок ответа (reply) внутри пузыря\n"
            "• Реплай на несколько сообщений + <code>.fd</code> — склеит реальные сообщения в такой же стиль\n\n"
            "<b>Флаги в конце или начале:</b> <code>--sticker</code> (скинет как WebP-стикер), <code>--photo</code> (картинкой), <code>--notime</code> (без времени)."
        ),
        "rendering": "<b>[FakeDialog]</b> Собираю пузыри...",
        "err_parse": "<b>[FakeDialog]</b> Не удалось разобрать реплики. Проверь формат: <code>Имя: текст</code>.",
    }

    def __init__(self):
        self.config = loader.ModuleConfig(
            loader.ConfigValue(
                "bg_style",
                "tg",
                lambda: self.strings["cfg_bg"],
                validator=loader.validators.Choice(["tg", "dark", "transparent"]),
            ),
            loader.ConfigValue(
                "show_time",
                True,
                lambda: self.strings["cfg_show_time"],
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "show_tail",
                True,
                lambda: self.strings["cfg_show_tail"],
                validator=loader.validators.Boolean(),
            ),
        )
        self._cache_dir = "/tmp/hikka_fakedialog_cache"
        os.makedirs(self._cache_dir, exist_ok=True)
        self._user_cache = {}

    async def client_ready(self, client, db):
        self.client = client
        self.db = db

    def _get_font(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        kind = "bold" if bold else "regular"
        cached_path = os.path.join(self._cache_dir, f"font_{kind}.ttf")
        if not os.path.exists(cached_path):
            local_candidates = (
                [
                    "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Medium.ttf",
                    "/usr/share/fonts/truetype/roboto/Roboto-Bold.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                    "/system/fonts/Roboto-Medium.ttf",
                    "/system/fonts/Roboto-Bold.ttf",
                ]
                if bold
                else [
                    "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Regular.ttf",
                    "/usr/share/fonts/truetype/roboto/Roboto-Regular.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                    "/system/fonts/Roboto-Regular.ttf",
                ]
            )
            for p in local_candidates:
                if os.path.exists(p):
                    cached_path = p
                    break
            else:
                for url in FONT_URLS[kind]:
                    try:
                        urllib.request.urlretrieve(url, cached_path)
                        if os.path.exists(cached_path) and os.path.getsize(cached_path) > 10000:
                            break
                    except Exception:
                        continue
        try:
            return ImageFont.truetype(cached_path, size=size)
        except Exception:
            return ImageFont.load_default()

    def _color_for_name(self, name: str, idx: int) -> str:
        if idx == 0:
            return TG_NAME_COLORS[0]
        if idx == 1:
            return TG_NAME_COLORS[1]
        h = sum(ord(c) for c in name)
        return TG_NAME_COLORS[h % len(TG_NAME_COLORS)]

    def _make_letter_avatar(self, name: str, size: int, color_hex: str) -> Image.Image:
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        rgb = tuple(int(color_hex.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
        bg_top = tuple(min(255, int(c * 0.85)) for c in rgb) + (255,)
        bg_bot = tuple(max(0, int(c * 0.55)) for c in rgb) + (255,)

        grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(grad)
        for y in range(size):
            t = y / max(1, size - 1)
            col = tuple(int(bg_top[i] * (1 - t) + bg_bot[i] * t) for i in range(4))
            gdraw.line([(0, y), (size, y)], fill=col)

        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        img.paste(grad, (0, 0), mask)

        clean = re.sub(r"[^A-Za-zА-Яа-яЁё0-9]", "", name).strip()
        letter = (clean[0] if clean else (name.strip()[0] if name.strip() else "?")).upper()
        font = self._get_font(int(size * 0.46), bold=True)
        bbox = draw.textbbox((0, 0), letter, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        draw.text(
            ((size - tw) / 2 - bbox[0], (size - th) / 2 - bbox[1]),
            letter,
            fill=(255, 255, 255, 255),
            font=font,
        )
        return img

    def _circle_crop(self, raw_bytes: bytes, size: int) -> Image.Image:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
        w, h = im.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        im = im.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.paste(im, (0, 0), mask)
        return out

    async def _resolve_sender(self, raw_sender: str, fallback_idx: int, av_size: int):
        key = raw_sender.strip()
        cache_key = f"{key.lower()}_{av_size}"
        if cache_key in self._user_cache:
            return self._user_cache[cache_key]

        display_name = key
        avatar_img = None
        color_hex = self._color_for_name(key, fallback_idx)

        if key.startswith("@") or key.isdigit():
            try:
                ent = await self.client.get_entity(int(key) if key.isdigit() else key)
                first = getattr(ent, "first_name", "") or ""
                last = getattr(ent, "last_name", "") or ""
                title = getattr(ent, "title", "") or ""
                display_name = (f"{first} {last}".strip() or title or key)
                color_hex = self._color_for_name(display_name, fallback_idx)
                photo_bytes = await self.client.download_profile_photo(ent, file=bytes)
                if photo_bytes:
                    avatar_img = self._circle_crop(photo_bytes, av_size)
            except Exception:
                pass

        if avatar_img is None:
            avatar_img = self._make_letter_avatar(display_name, av_size, color_hex)

        res = (display_name, avatar_img, color_hex)
        self._user_cache[cache_key] = res
        return res

    def _wrap_text(self, draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int):
        lines = []
        for raw_para in text.split("
"):
            if not raw_para.strip():
                lines.append("")
                continue
            words = raw_para.split(" ")
            cur = ""
            for w in words:
                test = f"{cur} {w}".strip() if cur else w
                bw = draw.textlength(test, font=font)
                if bw <= max_w:
                    cur = test
                else:
                    if cur:
                        lines.append(cur)
                    # Если одно длинное слово не влезает
                    if draw.textlength(w, font=font) > max_w:
                        chunk = ""
                        for ch in w:
                            if draw.textlength(chunk + ch, font=font) <= max_w:
                                chunk += ch
                            else:
                                if chunk:
                                    lines.append(chunk)
                                chunk = ch
                        cur = chunk
                    else:
                        cur = w
            if cur:
                lines.append(cur)
        return lines or [""]

    def _make_tg_gradient_bg(self, width: int, height: int) -> Image.Image:
        # Тёмно-фиолетовый неоновый градиент как на референсе
        bg = Image.new("RGBA", (width, height), (19, 10, 42, 255))
        draw = ImageDraw.Draw(bg)
        for y in range(height):
            t = y / max(1, height - 1)
            r = int(20 + 22 * (1 - abs(t - 0.55) * 1.4))
            g = int(10 + 8 * (1 - t))
            b = int(42 + 48 * (1 - abs(t - 0.6) * 1.3))
            draw.line([(0, y), (width, y)], fill=(max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), 255))

        # Мягкое фиолетово-синее свечение по центру/снизу
        glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        cx, cy = int(width * 0.48), int(height * 0.62)
        rx, ry = int(width * 0.55), int(height * 0.55)
        gdraw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(88, 36, 175, 115))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=max(30, width // 10)))
        bg = Image.alpha_composite(bg, glow)
        return bg

    def _draw_rounded_bubble(self, canvas: Image.Image, box, radius: int, fill, draw_tail: bool = False):
        x1, y1, x2, y2 = box
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle([x1, y1, x2, y2], radius=radius, fill=fill)
        if draw_tail:
            # Аккуратный нижний левый хвостик как в Telegram
            tail = [
                (x1 + 2, y2 - 22),
                (x1 - 10, y2),
                (x1 + 18, y2),
            ]
            d.polygon(tail, fill=fill)
        canvas.alpha_composite(layer)

    def _parse_entries(self, raw_text: str):
        lines = [ln.strip() for ln in re.split(r"
|\|", raw_text) if ln.strip()]
        entries = []
        base_dt = datetime.now(OMSK_TZ)
        sender_order = []

        for idx, line in enumerate(lines):
            # Формат: Имя [14:20] > Кому / Цитата: текст
            # Или просто: Имя: текст
            if ":" not in line:
                if entries:
                    entries[-1]["text"] += "
" + line
                continue

            head, text = line.split(":", 1)
            head = head.strip()
            text = text.strip()
            if not head or not text:
                continue

            custom_time = None
            tm = re.search(r"\[(\d{1,2}:\d{2})\]", head)
            if tm:
                custom_time = tm.group(1)
                head = re.sub(r"\s*\[\d{1,2}:\d{2}\]\s*", " ", head).strip()

            reply_to = None
            reply_text = None
            if ">" in head:
                left, right = head.split(">", 1)
                head = left.strip()
                right = right.strip()
                if "/" in right:
                    r_name, r_msg = right.split("/", 1)
                    reply_to = r_name.strip()
                    reply_text = r_msg.strip()
                else:
                    reply_to = right
                    reply_text = "Сообщение"

            norm_key = head.lower()
            if norm_key not in sender_order:
                sender_order.append(norm_key)
            s_idx = sender_order.index(norm_key)

            if not custom_time:
                msg_dt = base_dt + timedelta(minutes=idx)
                custom_time = msg_dt.strftime("%H:%M")

            entries.append(
                {
                    "raw_sender": head,
                    "sender_idx": s_idx,
                    "text": text,
                    "time": custom_time,
                    "reply_to": reply_to,
                    "reply_text": reply_text,
                }
            )
        return entries

    async def _render_dialog(self, entries, show_time: bool, bg_style: str, show_tail: bool) -> bytes:
        # Параметры геометрии в стиле Telegram (2x retina для чёткости)
        av_size = 84
        av_gap = 20
        pad_x = 46
        pad_y = 42
        bubble_gap = 22
        b_pad_x = 30
        b_pad_top = 20
        b_pad_bot = 22
        max_bubble_w = 720
        min_bubble_w = 240
        radius = 32

        font_name = self._get_font(31, bold=True)
        font_text = self._get_font(34, bold=False)
        font_time = self._get_font(23, bold=False)
        font_rep_name = self._get_font(25, bold=True)
        font_rep_text = self._get_font(25, bold=False)

        dummy = Image.new("RGBA", (10, 10))
        ddraw = ImageDraw.Draw(dummy)

        prepared = []
        max_total_w = 0
        total_h = pad_y * 2

        for i, item in enumerate(entries):
            disp_name, av_img, color_hex = await self._resolve_sender(
                item["raw_sender"], item["sender_idx"], av_size
            )
            # Группировка подряд идущих сообщений от одного человека
            is_same_prev = i > 0 and entries[i - 1]["raw_sender"].lower() == item["raw_sender"].lower()
            is_same_next = (
                i + 1 < len(entries) and entries[i + 1]["raw_sender"].lower() == item["raw_sender"].lower()
            )

            text_max_w = max_bubble_w - b_pad_x * 2
            wrapped = self._wrap_text(ddraw, item["text"], font_text, text_max_w)

            name_w = ddraw.textlength(disp_name, font=font_name) if not is_same_prev else 0
            lines_w = max((ddraw.textlength(ln, font=font_text) for ln in wrapped), default=0)

            rep_block_h = 0
            rep_w = 0
            if item.get("reply_to"):
                rep_block_h = 68
                rw1 = ddraw.textlength(item["reply_to"], font=font_rep_name)
                rw2 = ddraw.textlength(item["reply_text"] or "", font=font_rep_text)
                rep_w = min(text_max_w, max(rw1, rw2) + 26)

            time_str = item["time"] if show_time else ""
            time_w = ddraw.textlength(time_str, font=font_time) + 18 if show_time else 0

            last_line_w = ddraw.textlength(wrapped[-1], font=font_text) if wrapped else 0
            need_extra_time_row = False
            if show_time and (last_line_w + time_w + 14 > text_max_w):
                need_extra_time_row = True

            content_w = max(name_w, lines_w, rep_w)
            if show_time and not need_extra_time_row:
                content_w = max(content_w, last_line_w + time_w + 16)

            bubble_w = int(max(min_bubble_w, min(max_bubble_w, content_w + b_pad_x * 2)))

            line_h = 43
            name_h = 42 if not is_same_prev else 0
            extra_time_h = 24 if need_extra_time_row else 0
            bubble_h = int(b_pad_top + name_h + rep_block_h + len(wrapped) * line_h + extra_time_h + b_pad_bot)

            row_w = pad_x * 2 + av_size + av_gap + bubble_w
            if row_w > max_total_w:
                max_total_w = row_w

            gap_after = (10 if is_same_next else bubble_gap) if i + 1 < len(entries) else 0
            total_h += bubble_h + gap_after

            prepared.append(
                {
                    "disp_name": disp_name,
                    "avatar": av_img,
                    "color_hex": color_hex,
                    "wrapped": wrapped,
                    "bubble_w": bubble_w,
                    "bubble_h": bubble_h,
                    "line_h": line_h,
                    "name_h": name_h,
                    "rep_block_h": rep_block_h,
                    "reply_to": item.get("reply_to"),
                    "reply_text": item.get("reply_text"),
                    "time_str": time_str,
                    "is_same_prev": is_same_prev,
                    "is_same_next": is_same_next,
                    "gap_after": gap_after,
                }
            )

        canvas_w = max(620, max_total_w)
        canvas_h = max(240, total_h)

        if bg_style == "tg":
            canvas = self._make_tg_gradient_bg(canvas_w, canvas_h)
        elif bg_style == "dark":
            canvas = Image.new("RGBA", (canvas_w, canvas_h), (15, 19, 25, 255))
        else:
            canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

        draw = ImageDraw.Draw(canvas)
        bubble_fill = (27, 36, 48, 245)  # точный цвет тёмного пузыря Telegram (#1B2430)

        cur_y = pad_y
        for p in prepared:
            bx1 = pad_x + av_size + av_gap
            by1 = cur_y
            bx2 = bx1 + p["bubble_w"]
            by2 = by1 + p["bubble_h"]

            # Аватарка ставится у последнего пузыря серии (как в Telegram)
            if not p["is_same_next"]:
                av_y = by2 - av_size
                canvas.alpha_composite(p["avatar"], (pad_x, av_y))

            self._draw_rounded_bubble(
                canvas,
                (bx1, by1, bx2, by2),
                radius=radius,
                fill=bubble_fill,
                draw_tail=(show_tail and not p["is_same_next"]),
            )
            draw = ImageDraw.Draw(canvas)

            tx = bx1 + b_pad_x
            ty = by1 + b_pad_top

            if not p["is_same_prev"]:
                draw.text((tx, ty), p["disp_name"], fill=p["color_hex"], font=font_name)
                ty += p["name_h"]

            if p["rep_block_h"] > 0:
                bar_col = p["color_hex"]
                draw.rounded_rectangle(
                    [tx, ty + 4, tx + 5, ty + p["rep_block_h"] - 8],
                    radius=3,
                    fill=bar_col,
                )
                draw.text((tx + 16, ty + 2), p["reply_to"], fill=bar_col, font=font_rep_name)
                draw.text(
                    (tx + 16, ty + 31),
                    (p["reply_text"] or "")[:48],
                    fill=(175, 188, 204, 255),
                    font=font_rep_text,
                )
                ty += p["rep_block_h"]

            for ln in p["wrapped"]:
                draw.text((tx, ty), ln, fill=(242, 245, 249, 255), font=font_text)
                ty += p["line_h"]

            if p["time_str"]:
                tw = draw.textlength(p["time_str"], font=font_time)
                draw.text(
                    (bx2 - b_pad_x - tw + 6, by2 - 34),
                    p["time_str"],
                    fill=(132, 148, 168, 255),
                    font=font_time,
                )

            cur_y = by2 + p["gap_after"]

        out = io.BytesIO()
        canvas.save(out, format="WEBP", lossless=True)
        out.seek(0)
        return out.getvalue()

    @loader.command()
    async def fd(self, message):
        """Сделать фейковые пузыри Telegram с несколькими людьми: .fd Имя1: текст | Имя2: ответ"""
        raw = utils.get_args_raw(message)
        as_sticker = False
        force_photo = False
        show_time = bool(self.config["show_time"])

        if "--sticker" in raw:
            as_sticker = True
            raw = raw.replace("--sticker", "").strip()
        if "--photo" in raw:
            force_photo = True
            raw = raw.replace("--photo", "").strip()
        if "--notime" in raw:
            show_time = False
            raw = raw.replace("--notime", "").strip()

        entries = []
        if raw:
            entries = self._parse_entries(raw)
        elif message.is_reply:
            rep = await message.get_reply_message()
            if rep and (rep.text or rep.raw_text):
                sender = await rep.get_sender()
                s_name = (
                    f"{getattr(sender, 'first_name', '') or ''} {getattr(sender, 'last_name', '') or ''}".strip()
                    or getattr(sender, "title", "")
                    or "Пользователь"
                )
                msg_time = (rep.date.astimezone(OMSK_TZ)).strftime("%H:%M") if rep.date else datetime.now(OMSK_TZ).strftime("%H:%M")
                entries = [
                    {
                        "raw_sender": f"@{sender.username}" if getattr(sender, "username", None) else s_name,
                        "sender_idx": 0,
                        "text": rep.raw_text,
                        "time": msg_time,
                        "reply_to": None,
                        "reply_text": None,
                    }
                ]

        if not entries:
            await utils.answer(message, self.strings["no_args"])
            return

        status_msg = await utils.answer(message, self.strings["rendering"])
        try:
            webp_bytes = await self._render_dialog(
                entries,
                show_time=show_time,
                bg_style=self.config["bg_style"],
                show_tail=bool(self.config["show_tail"]),
            )
            bio = io.BytesIO(webp_bytes)
            bio.name = "fake_dialog.webp" if as_sticker and not force_photo else "fake_dialog.png"

            if not as_sticker or force_photo:
                im = Image.open(io.BytesIO(webp_bytes))
                png_bio = io.BytesIO()
                im.save(png_bio, format="PNG")
                png_bio.seek(0)
                png_bio.name = "fake_dialog.png"
                await self.client.send_file(
                    message.chat_id,
                    png_bio,
                    reply_to=message.reply_to_msg_id,
                )
            else:
                await self.client.send_file(
                    message.chat_id,
                    bio,
                    reply_to=message.reply_to_msg_id,
                )
            if status_msg:
                await status_msg.delete()
        except Exception as e:
            await utils.answer(message, f"<b>[FakeDialog]</b> Ошибка генерации: <code>{utils.escape_html(str(e))}</code>")

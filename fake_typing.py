# meta developer: @your_username

import asyncio
from telethon.tl.types import Message
from .. import loader, utils


ACTIONS = {
    "typing": ("typing", "печатает…"),
    "text": ("typing", "печатает…"),
    "voice": ("record-audio", "записывает голосовое…"),
    "audio": ("record-audio", "записывает голосовое…"),
    "round": ("record-round", "записывает кружочек…"),
    "video": ("record-round", "записывает кружочек…"),
    "photo": ("photo", "отправляет фото…"),
    "doc": ("document", "отправляет файл…"),
    "file": ("document", "отправляет файл…"),
    "game": ("game", "играет…"),
    "cancel": ("cancel", "сброс статуса"),
}


@loader.tds
class FakeTypingMod(loader.Module):
    """Имитация статуса «печатает...» (и других статусов) в выбранном чате из любого другого чата"""

    strings = {
        "name": "FakeTyping",
        "cfg_max": "Максимальная длительность в секундах (0 = бесконечно до .stoptype)",
        "bad_args": (
            "<b>Неверный формат, балбес.</b>\n\n"
            "Примеры запуска из любого чата:\n"
            "• <code>.ftype @username 60</code> — печатает 60 сек.\n"
            "• <code>.ftype 123456789 0</code> — печатает бесконечно до стопа\n"
            "• <code>.ftype @username 120 voice</code> — записывает голосовое 2 мин.\n"
            "• <code>.ftype @username 30 round</code> — записывает кружочек 30 сек.\n\n"
            "Остановить: <code>.stoptype @username</code> или <code>.stoptype all</code>"
        ),
        "not_found": "Не смог найти чат/пользователя <code>{}</code>. Проверь юзернейм или ID.",
        "started": (
            "✍️ Запустил статус <b>«{}»</b> в чате <b>{}</b> (<code>{}</code>)\n"
            "⏱ Длительность: <b>{}</b>"
        ),
        "stopped_one": "🛑 Остановил имитацию статуса в чате <b>{}</b> (<code>{}</code>).",
        "stopped_all": "🛑 Остановил все активные задачи статуса (<code>{}</code> шт.).",
        "no_active": "Сейчас нигде статус не крутится, балбес.",
        "active_list": "<b>Активные статусы:</b>\n\n{}",
    }

    def __init__(self):
        self.config = loader.ModuleConfig(
            loader.ConfigValue(
                "max_duration",
                0,
                lambda: self.strings("cfg_max"),
                validator=loader.validators.Integer(minimum=0, maximum=86400),
            )
        )
        self._tasks: dict[int, dict] = {}

    async def client_ready(self, client, db):
        self.client = client
        self.db = db

    async def on_unload(self):
        for info in list(self._tasks.values()):
            task = info.get("task")
            if task and not task.done():
                task.cancel()
        self._tasks.clear()

    async def _typing_loop(self, chat_id: int, action: str, duration: int):
        started = asyncio.get_running_loop().time()
        try:
            while True:
                if duration > 0 and (asyncio.get_running_loop().time() - started) >= duration:
                    break
                async with self.client.action(chat_id, action):
                    step = 4.5
                    if duration > 0:
                        rem = duration - (asyncio.get_running_loop().time() - started)
                        if rem <= 0:
                            break
                        step = min(step, rem)
                    await asyncio.sleep(step)
        except asyncio.CancelledError:
            pass
        finally:
            try:
                async with self.client.action(chat_id, "cancel"):
                    pass
            except Exception:
                pass
            cur = self._tasks.get(chat_id)
            if cur and cur.get("task") is asyncio.current_task():
                self._tasks.pop(chat_id, None)

    @loader.command()
    async def ftype(self, message: Message):
        """Запустить статус «печатает» в выбранном чате: .ftype <@user|id> [секунды] [тип]"""
        args = utils.get_args(message)
        if not args:
            await utils.answer(message, self.strings("bad_args"))
            return

        target_raw = args[0]
        duration = 60
        mode_key = "typing"

        if len(args) >= 2:
            if args[1].isdigit():
                duration = int(args[1])
            elif args[1].lower() in ACTIONS:
                mode_key = args[1].lower()
            else:
                await utils.answer(message, self.strings("bad_args"))
                return

        if len(args) >= 3:
            if args[2].lower() in ACTIONS:
                mode_key = args[2].lower()
            elif args[2].isdigit():
                duration = int(args[2])
            else:
                await utils.answer(message, self.strings("bad_args"))
                return

        max_dur = self.config["max_duration"]
        if max_dur > 0 and (duration == 0 or duration > max_dur):
            duration = max_dur

        try:
            target = int(target_raw) if target_raw.lstrip("-").isdigit() else target_raw
            entity = await self.client.get_entity(target)
        except Exception:
            await utils.answer(message, self.strings("not_found").format(utils.escape_html(target_raw)))
            return

        chat_id = utils.get_chat_id(entity)
        title = utils.escape_html(getattr(entity, "title", None) or getattr(entity, "first_name", None) or str(chat_id))
        action, label = ACTIONS[mode_key]

        old = self._tasks.pop(chat_id, None)
        if old and old.get("task") and not old["task"].done():
            old["task"].cancel()

        task = asyncio.create_task(self._typing_loop(chat_id, action, duration))
        self._tasks[chat_id] = {
            "task": task,
            "title": title,
            "label": label,
            "duration": duration,
        }

        dur_text = "бесконечно (до .stoptype)" if duration == 0 else f"{duration} сек."
        await utils.answer(
            message,
            self.strings("started").format(label, title, chat_id, dur_text),
        )

    @loader.command()
    async def stoptype(self, message: Message):
        """Остановить статус в чате: .stoptype <@user|id|all>"""
        arg = utils.get_args_raw(message).strip()
        if not self._tasks:
            await utils.answer(message, self.strings("no_active"))
            return

        if not arg or arg.lower() == "all":
            cnt = len(self._tasks)
            for info in list(self._tasks.values()):
                t = info.get("task")
                if t and not t.done():
                    t.cancel()
            self._tasks.clear()
            await utils.answer(message, self.strings("stopped_all").format(cnt))
            return

        try:
            target = int(arg) if arg.lstrip("-").isdigit() else arg
            entity = await self.client.get_entity(target)
            chat_id = utils.get_chat_id(entity)
            title = utils.escape_html(getattr(entity, "title", None) or getattr(entity, "first_name", None) or str(chat_id))
        except Exception:
            if arg.lstrip("-").isdigit():
                chat_id = int(arg)
                title = str(chat_id)
            else:
                await utils.answer(message, self.strings("not_found").format(utils.escape_html(arg)))
                return

        info = self._tasks.pop(chat_id, None)
        if not info:
            await utils.answer(message, self.strings("no_active"))
            return

        t = info.get("task")
        if t and not t.done():
            t.cancel()
        await utils.answer(message, self.strings("stopped_one").format(title, chat_id))

    @loader.command()
    async def typelist(self, message: Message):
        """Показать, в каких чатах сейчас крутится статус"""
        if not self._tasks:
            await utils.answer(message, self.strings("no_active"))
            return

        rows = []
        for cid, info in self._tasks.items():
            dur = "∞" if info["duration"] == 0 else f"{info['duration']}с"
            rows.append(f"• <b>{info['title']}</b> (<code>{cid}</code>) — {info['label']} [{dur}]")
        await utils.answer(message, self.strings("active_list").format("\n".join(rows)))

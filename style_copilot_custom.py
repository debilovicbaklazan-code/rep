# meta developer: @palko

import asyncio
import json
import random
import re
import time
import urllib.request
from telethon.tl.types import Message
from .. import loader, utils


STOP_WORDS = {
    "и", "в", "во", "не", "что", "он", "на", "я", "с", "со", "как", "а", "то",
    "все", "всё", "она", "так", "его", "но", "да", "ты", "к", "у", "же", "вы",
    "за", "бы", "по", "только", "ее", "её", "мне", "было", "вот", "от", "меня",
    "еще", "ещё", "нет", "о", "из", "ему", "теперь", "когда", "даже", "ну",
    "вдруг", "ли", "если", "уже", "или", "ни", "быть", "был", "него", "до",
    "вас", "нибудь", "опять", "уж", "вам", "ведь", "там", "потом", "себя",
    "ничего", "ей", "может", "они", "тут", "где", "есть", "надо", "ней", "для",
    "мы", "тебя", "их", "чем", "была", "сам", "чтоб", "без", "будто", "чего",
    "раз", "тоже", "себе", "под", "будет", "ж", "тогда", "кто", "этот", "того",
    "потому", "этого", "какой", "совсем", "ним", "здесь", "этом", "один",
    "почти", "мой", "тем", "чтобы", "нее", "неё", "сейчас", "были", "куда",
    "зачем", "всех", "никогда", "можно", "при", "наконец", "два", "об",
    "другой", "хоть", "после", "над", "больше", "тот", "через", "эти", "нас",
    "про", "всего", "них", "какая", "много", "разве", "три", "эту", "моя",
    "впрочем", "хорошо", "свою", "этой", "перед", "иногда", "лучше", "чуть",
    "том", "нельзя", "такой", "им", "более", "всегда", "конечно", "всю", "между",
    "это", "просто", "вообще", "короче", "типа", "кстати", "блин", "очень",
    "буду", "будет", "будем", "будут", "свой", "своя", "своё", "свои",
}

TENSION_MARKERS = (
    "бесишь", "достал", "задолбал", "отстань", "пофиг", "пох", "похуй", "надоел",
    "хватит", "устал", "устала", "обид", "злюсь", "бесит", "всё равно", "все равно",
    "как хочешь", "делай что хочешь", "не пиши", "забей", "игнор", "молчишь",
    "опять ты", "вечно ты", "никогда не", "почему ты", "тебе плевать", "не надо",
    "нормально всё", "нормально все", "ясно", "ок.", "пон.", "угу.",
)

WARM_MARKERS = (
    "люблю", "солнышк", "зай", "зая", "кот", "котик", "кис", "малыш", "родн",
    "мил", "нежн", "целу", "обним", "скуча", "обожа", "прости", "извини", "мир",
)


def _box(title: str, subtitle: str, body: str, footer: str = "") -> str:
    lines = [
        f"╭─── <b>{title}</b> ───",
        f"│ <i>{subtitle}</i>",
        "├──────────────────",
    ]
    for line in body.strip().splitlines():
        lines.append(f"│ {line}")
    if footer:
        lines.append("├──────────────────")
        lines.append(f"│ {footer}")
    lines.append("╰──────────────────")
    return "\n".join(lines)


def _detect_conflict(messages: list[str]) -> tuple[int, list[str]]:
    score = 0
    hits = []
    for text in messages:
        low = text.lower().strip()
        for m in TENSION_MARKERS:
            if m in low:
                score += 2
                if m not in hits:
                    hits.append(m)
        if low.endswith(".") and len(low.split()) <= 3:
            score += 1
        if "!" in text and not any(w in low for w in WARM_MARKERS):
            score += 1
        if "?" in text and len(low.split()) <= 6:
            score += 1
    return min(score, 10), hits[:5]


def _extract_style_profile(my_msgs: list[str]) -> dict:
    if not my_msgs:
        return {
            "count": 0,
            "avg_len": 35,
            "avg_words": 6,
            "lower_ratio": 50,
            "no_dot_ratio": 70,
            "paren_smile_ratio": 0,
            "emoji_ratio": 0,
            "question_ratio": 10,
            "top_words": [],
            "endearments": [],
            "slang": [],
            "samples": [],
        }

    total = len(my_msgs)
    chars = sum(len(m) for m in my_msgs)
    words_total = sum(len(re.findall(r"[а-яёa-z]+", m.lower())) for m in my_msgs)
    lower_cnt = sum(1 for m in my_msgs if m and m[0].islower())
    no_dot_cnt = sum(1 for m in my_msgs if not m.rstrip().endswith("."))
    paren_cnt = sum(1 for m in my_msgs if ")" in m)
    emoji_cnt = sum(1 for m in my_msgs if re.search(r"[\U0001F300-\U0001FAFF❤✨]", m))
    q_cnt = sum(1 for m in my_msgs if "?" in m)

    freq: dict[str, int] = {}
    endear_freq: dict[str, int] = {}
    slang_candidates = (
        "пон", "ок", "окей", "хз", "лан", "ладно", "короче", "типа", "блин",
        "лол", "кек", "че", "чё", "ща", "щас", "норм", "спс", "ага", "угу",
    )
    slang_freq: dict[str, int] = {}
    samples: list[str] = []

    for m in my_msgs:
        clean_m = m.strip()
        if 4 <= len(clean_m) <= 110 and not clean_m.startswith("http"):
            samples.append(clean_m)

        words = re.findall(r"[а-яёa-z]+", clean_m.lower())
        for w in words:
            if w in slang_candidates:
                slang_freq[w] = slang_freq.get(w, 0) + 1
            if any(w.startswith(stem) for stem in WARM_MARKERS):
                endear_freq[w] = endear_freq.get(w, 0) + 1
            if len(w) >= 3 and w not in STOP_WORDS and w not in slang_candidates:
                freq[w] = freq.get(w, 0) + 1

    top_words = [w for w, _ in sorted(freq.items(), key=lambda x: x[1], reverse=True)[:12]]
    endearments = [w for w, _ in sorted(endear_freq.items(), key=lambda x: x[1], reverse=True)[:5]]
    slang = [w for w, _ in sorted(slang_freq.items(), key=lambda x: x[1], reverse=True)[:6]]

    return {
        "count": total,
        "avg_len": max(8, round(chars / total)),
        "avg_words": max(2, round(words_total / total)),
        "lower_ratio": round((lower_cnt / total) * 100),
        "no_dot_ratio": round((no_dot_cnt / total) * 100),
        "paren_smile_ratio": round((paren_cnt / total) * 100),
        "emoji_ratio": round((emoji_cnt / total) * 100),
        "question_ratio": round((q_cnt / total) * 100),
        "top_words": top_words,
        "endearments": endearments,
        "slang": slang,
        "samples": samples[-25:],
    }


def _format_in_user_style(parts: list[str], profile: dict, add_smile: bool = False) -> str:
    text = " ".join(p.strip() for p in parts if p and p.strip())
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""

    if profile.get("lower_ratio", 0) >= 55:
        # Сохраняем акронимы вроде ХЗ/ОK в верхнем регистре, остальное — с маленькой
        tokens = text.split(" ")
        new_tokens = []
        for idx, tok in enumerate(tokens):
            if tok.isupper() and len(tok) <= 3:
                new_tokens.append(tok)
            elif idx == 0:
                new_tokens.append(tok[0].lower() + tok[1:] if tok else tok)
            else:
                new_tokens.append(tok)
        text = " ".join(new_tokens)

    if profile.get("no_dot_ratio", 0) >= 65:
        text = text.rstrip(".")

    if add_smile and profile.get("paren_smile_ratio", 0) >= 20 and not text.endswith((")", "?", "!")):
        text += ")"

    return text


def _synthesize_from_user_corpus(
    profile: dict,
    other_msgs: list[str],
    tension: int,
    user_hint: str,
    force_peace: bool = False,
) -> list[str]:
    """Собирает фразы строго из словаря, привычек и примеров самого пользователя (без заготовленных шаблон-текстов)."""
    samples = profile.get("samples") or []
    words = profile.get("top_words") or []
    slang = profile.get("slang") or []
    endear = profile.get("endearments") or []
    avg_words = profile.get("avg_words", 6)

    other_keywords = []
    if other_msgs:
        last_words = re.findall(r"[а-яёa-z]{3,}", other_msgs[-1].lower())
        other_keywords = [w for w in last_words if w not in STOP_WORDS][:3]

    variants: list[str] = []
    is_conflict = force_peace or tension >= 4

    # 1. Адаптация реальных фраз самого пользователя под текущий контекст/тон
    matching_samples = []
    if other_keywords:
        for s in samples:
            s_low = s.lower()
            if any(kw in s_low for kw in other_keywords):
                matching_samples.append(s)

    pool = matching_samples if matching_samples else samples
    if pool:
        picked = random.sample(pool, k=min(2, len(pool)))
        for s in picked:
            cleaned = s
            if is_conflict:
                # Убираем резкие маркеры из цитаты, если такие попались
                for bad in TENSION_MARKERS:
                    cleaned = re.sub(re.escape(bad), "", cleaned, flags=re.IGNORECASE).strip()
            if cleaned:
                variants.append(_format_in_user_style([cleaned], profile, add_smile=not is_conflict))

    # 2. Сборка фраз из собственных слов, сленга, ласковых обращений и подсказки/контекста
    marker = slang[0] if slang else (words[0] if words else "")
    affection = endear[0] if endear else ""

    for _ in range(4):
        chunks: list[str] = []
        if is_conflict:
            if affection:
                chunks.append(affection)
            if marker:
                chunks.append(marker)
            if user_hint:
                chunks.append(user_hint)
            elif other_keywords:
                chunks.append(f"про {other_keywords[0]} спокойно давай")
            else:
                tie_words = [w for w in words if w not in STOP_WORDS][:2]
                chunks.append(" ".join(["давай без кипиша", *tie_words]))
        else:
            if marker:
                chunks.append(marker)
            if user_hint:
                chunks.append(user_hint)
            elif other_keywords:
                extra = [w for w in words if w != other_keywords[0]][:2]
                chunks.append(" ".join([other_keywords[0], *extra]))
            elif words:
                chunks.append(" ".join(words[: min(len(words), max(2, avg_words // 2))]))
            if affection and random.random() < 0.45:
                chunks.append(affection)

        candidate = _format_in_user_style(chunks, profile, add_smile=not is_conflict)
        if candidate and candidate not in variants:
            variants.append(candidate)
        if len(variants) >= 3:
            break

    while len(variants) < 3:
        fallback_token = (words + slang + ["ок"])[len(variants) % max(1, len(words + slang + ["ок"]))]
        variants.append(_format_in_user_style([fallback_token], profile))

    return variants[:3]


def _call_openai_compatible(
    api_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
) -> str:
    endpoint = api_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint += "/chat/completions"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.85,
        "max_tokens": 350,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read().decode("utf-8")
    parsed = json.loads(raw)
    return parsed["choices"][0]["message"]["content"].strip()


@loader.tds
class StyleCopilotMod(loader.Module):
    """Генерация фраз строго в твоём стиле на основе твоих сообщений (без готовых шаблонов)"""

    strings = {
        "name": "StyleCopilot",
        "cfg_scan": "Сколько последних сообщений сканировать для изучения стиля и контекста",
        "cfg_api_key": "API-ключ OpenAI-совместимой нейросети (с ним нейросеть пишет новые фразы под твой стиль; без него — синтез из твоих сообщений/слов)",
        "cfg_api_url": "Базовый URL API (по умолчанию https://api.openai.com/v1)",
        "cfg_model": "Модель нейросети при наличии API-ключа (например gpt-4o-mini)",
        "cfg_autochats": "Список ID/юзернеймов чатов для авторежима через запятую (пусто = только включённые через .autostyle)",
        "cfg_autopeace": "Автоматически помогать разруливать напряжение в твоём стиле",
        "cfg_autoreply": "Автоматически отвечать в твоём стиле во включённых чатах",
        "cfg_delay_min": "Минимальная задержка перед автоответом в секундах",
        "cfg_delay_max": "Максимальная задержка перед автоответом в секундах",
        "cfg_cooldown": "Пауза между автоответами в одном чате в секундах",
    }

    def __init__(self):
        self.config = loader.ModuleConfig(
            loader.ConfigValue(
                "scan_limit",
                400,
                lambda: self.strings("cfg_scan"),
                validator=loader.validators.Integer(minimum=30, maximum=3000),
            ),
            loader.ConfigValue(
                "api_key",
                "",
                lambda: self.strings("cfg_api_key"),
                validator=loader.validators.Hidden(),
            ),
            loader.ConfigValue(
                "api_url",
                "https://api.openai.com/v1",
                lambda: self.strings("cfg_api_url"),
            ),
            loader.ConfigValue(
                "model",
                "gpt-4o-mini",
                lambda: self.strings("cfg_model"),
            ),
            loader.ConfigValue(
                "auto_chats",
                "",
                lambda: self.strings("cfg_autochats"),
            ),
            loader.ConfigValue(
                "auto_peace",
                True,
                lambda: self.strings("cfg_autopeace"),
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "auto_reply",
                True,
                lambda: self.strings("cfg_autoreply"),
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "delay_min",
                3.0,
                lambda: self.strings("cfg_delay_min"),
                validator=loader.validators.Float(minimum=0.5, maximum=60.0),
            ),
            loader.ConfigValue(
                "delay_max",
                8.0,
                lambda: self.strings("cfg_delay_max"),
                validator=loader.validators.Float(minimum=1.0, maximum=120.0),
            ),
            loader.ConfigValue(
                "cooldown",
                45,
                lambda: self.strings("cfg_cooldown"),
                validator=loader.validators.Integer(minimum=5, maximum=3600),
            ),
        )
        self._last_auto_ts: dict[int, float] = {}
        self._busy_chats: set[int] = set()

    async def client_ready(self, client, db):
        self.client = client
        self.db = db
        self._me = await client.get_me()

    def _enabled_chats(self) -> set[int]:
        saved = set(self.db.get(self.strings("name"), "auto_enabled", []))
        raw_cfg = (self.config["auto_chats"] or "").strip()
        if raw_cfg:
            for part in raw_cfg.split(","):
                part = part.strip().lstrip("@")
                if part.lstrip("-").isdigit():
                    saved.add(int(part))
        return saved

    def _set_chat_enabled(self, chat_id: int, enabled: bool):
        saved = set(self.db.get(self.strings("name"), "auto_enabled", []))
        if enabled:
            saved.add(chat_id)
        else:
            saved.discard(chat_id)
        self.db.set(self.strings("name"), "auto_enabled", list(saved))

    async def _gather_context(self, chat_id: int, limit: int | None = None) -> tuple[list[str], list[str], list[str]]:
        lim = limit or self.config["scan_limit"]
        my_msgs: list[str] = []
        other_msgs: list[str] = []
        recent_thread: list[str] = []

        raw = []
        async for msg in self.client.iter_messages(chat_id, limit=lim):
            if not isinstance(msg, Message) or not msg.text or msg.text.startswith("."):
                continue
            raw.append(msg)

        raw.reverse()
        for msg in raw:
            is_me = bool(msg.out or msg.sender_id == self._me.id)
            clean = msg.text.strip()
            if is_me:
                my_msgs.append(clean)
            else:
                other_msgs.append(clean)

        for msg in raw[-14:]:
            who = "Я" if (msg.out or msg.sender_id == self._me.id) else "Собеседник"
            recent_thread.append(f"{who}: {msg.text.strip()}")

        return my_msgs, other_msgs, recent_thread

    async def _generate_variants(
        self,
        profile: dict,
        recent_thread: list[str],
        other_msgs: list[str],
        tension: int,
        user_hint: str,
        force_peace: bool = False,
    ) -> tuple[str, list[str]]:
        api_key = (self.config["api_key"] or "").strip()
        if api_key:
            examples_block = "\n".join(f"- {s}" for s in (profile.get("samples") or [])[-15:]) or "- (нет примеров)"
            style_desc = (
                f"Средняя длина сообщения: ~{profile['avg_len']} симв. (~{profile['avg_words']} слов). "
                f"Начинает с маленькой буквы: {profile['lower_ratio']}%. "
                f"Без точки в конце: {profile['no_dot_ratio']}%. "
                f"Скобочки ')': {profile['paren_smile_ratio']}%, эмодзи: {profile['emoji_ratio']}%. "
                f"Частые слова: {', '.join(profile['top_words'][:10]) or 'нет'}. "
                f"Сленг/маркеры: {', '.join(profile['slang']) or 'нет'}. "
                f"Ласковые слова: {', '.join(profile['endearments']) or 'нет'}."
            )
            goal = (
                "В диалоге напряжение/ссора. Напиши 3 новых сообщения от первого лица в точности в моём стиле "
                "(не как ИИ и не как готовые шаблоны психолога), чтобы мягко сбить напряжение и помириться."
                if (force_peace or tension >= 4)
                else "Напиши 3 новых сообщения от первого лица в точности в моём стиле в ответ на контекст."
            )
            if user_hint:
                goal += f" Учти мою мысль: {user_hint}."

            sys_prompt = (
                "Ты пишешь сообщения строго от лица пользователя в его реальной манере общения. "
                "Не используй готовые шаблонные фразы из книжек — пиши живо, естественно и подражай его реальным примерам, "
                "длине, регистру и пунктуации. Выдай ровно 3 строки в формате:\n"
                "1) ...\n2) ...\n3) ..."
            )
            usr_prompt = (
                f"Метрики стиля:\n{style_desc}\n\n"
                f"Мои реальные сообщения из этого чата:\n{examples_block}\n\n"
                f"Последние реплики в чате:\n" + "\n".join(recent_thread[-12:]) + f"\n\nЗадача: {goal}"
            )
            try:
                raw = await asyncio.to_thread(
                    _call_openai_compatible,
                    self.config["api_url"],
                    api_key,
                    self.config["model"],
                    sys_prompt,
                    usr_prompt,
                )
                lines = [
                    re.sub(r"^\d+[\)\.\-]\s*", "", ln.strip())
                    for ln in raw.splitlines()
                    if ln.strip()
                ]
                if lines:
                    return "AI • Генерация по твоим примерам", lines[:3]
            except Exception:
                pass

        return (
            "Синтез из твоих сообщений и слов",
            _synthesize_from_user_corpus(profile, other_msgs, tension, user_hint, force_peace),
        )

    @loader.watcher(out=True)
    async def out_style_watcher(self, message: Message):
        """Автоматически дописывает твои сообщения в профиль стиля"""
        if not isinstance(message, Message) or not message.text or message.text.startswith("."):
            return
        chat_id = utils.get_chat_id(message)
        if not chat_id:
            return
        profiles = self.db.get(self.strings("name"), "profiles", {})
        cur = profiles.get(str(chat_id))
        if cur:
            txt = message.text.strip()
            samples = cur.get("samples", [])
            if 4 <= len(txt) <= 110 and not txt.startswith("http"):
                samples.append(txt)
                cur["samples"] = samples[-25:]
            cnt = cur.get("count", 0)
            new_cnt = cnt + 1
            cur["count"] = new_cnt
            cur["avg_len"] = max(8, round((cur.get("avg_len", len(txt)) * cnt + len(txt)) / new_cnt))
            if txt and txt[0].islower():
                cur["lower_ratio"] = min(100, round((cur.get("lower_ratio", 0) * cnt + 100) / new_cnt))
            if not txt.rstrip().endswith("."):
                cur["no_dot_ratio"] = min(100, round((cur.get("no_dot_ratio", 0) * cnt + 100) / new_cnt))
            if ")" in txt:
                cur["paren_smile_ratio"] = min(100, round((cur.get("paren_smile_ratio", 0) * cnt + 100) / new_cnt))
            profiles[str(chat_id)] = cur
            self.db.set(self.strings("name"), "profiles", profiles)

    @loader.watcher(in_=True)
    async def auto_copilot_watcher(self, message: Message):
        """Автоматически отвечает в твоём стиле и разруливает напряжение во включённых чатах"""
        if not isinstance(message, Message) or not message.text or message.text.startswith("."):
            return
        if message.is_channel and not message.is_group:
            return

        chat_id = utils.get_chat_id(message)
        if not chat_id or chat_id not in self._enabled_chats():
            return
        if chat_id in self._busy_chats:
            return

        now = time.time()
        if (now - self._last_auto_ts.get(chat_id, 0.0)) < float(self.config["cooldown"]):
            return

        self._busy_chats.add(chat_id)
        try:
            my_msgs, other_msgs, recent = await self._gather_context(chat_id, limit=200)
            if not my_msgs and not other_msgs:
                return

            tension, _ = _detect_conflict(recent[-8:])
            is_conflict = tension >= 4 and bool(self.config["auto_peace"])

            if not is_conflict and not self.config["auto_reply"]:
                return

            profiles = self.db.get(self.strings("name"), "profiles", {})
            prof = profiles.get(str(chat_id)) or _extract_style_profile(my_msgs)

            d_min = float(self.config["delay_min"])
            d_max = max(d_min, float(self.config["delay_max"]))
            delay = random.uniform(d_min, d_max)

            async with self.client.action(chat_id, "typing"):
                await asyncio.sleep(min(delay, 4.5))
            if delay > 4.5:
                await asyncio.sleep(delay - 4.5)

            _, variants = await self._generate_variants(
                prof, recent, other_msgs, tension, "", force_peace=is_conflict
            )
            if not variants:
                return

            await self.client.send_message(chat_id, variants[0])
            self._last_auto_ts[chat_id] = time.time()
        except Exception:
            pass
        finally:
            self._busy_chats.discard(chat_id)

    @loader.command()
    async def autostyle(self, message: Message):
        """Включить или выключить авторежим (автоответы и авто-разруливание) в текущем чате"""
        chat_id = utils.get_chat_id(message)
        arg = utils.get_args_raw(message).strip().lower()

        enabled_set = self._enabled_chats()
        if arg in ("on", "1", "да", "вкл"):
            new_state = True
        elif arg in ("off", "0", "нет", "выкл"):
            new_state = False
        else:
            new_state = chat_id not in enabled_set

        self._set_chat_enabled(chat_id, new_state)
        status_txt = "ВКЛЮЧЁН ✅" if new_state else "ВЫКЛЮЧЕН 🛑"
        body = (
            f"Чат: <code>{chat_id}</code>\n"
            f"Авторежим: <b>{status_txt}</b>\n\n"
            f"• Автоответы в твоём стиле: <b>{'да' if self.config['auto_reply'] else 'нет'}</b>\n"
            f"• Авто-помощь при ссорах: <b>{'да' if self.config['auto_peace'] else 'нет'}</b>\n"
            f"• Анти-спам кулдаун: <b>{self.config['cooldown']} сек.</b>"
        )
        await utils.answer(
            message,
            _box("АВТОПИЛОТ СТИЛЯ ⚡", "Автоматическая работа в диалоге", body, "Переключить: <code>.autostyle</code>"),
        )

    @loader.command()
    async def mystyle(self, message: Message):
        """Проанализировать твою манеру общения и сохранить примеры фраз"""
        chat_id = utils.get_chat_id(message)
        status = await utils.answer(message, "🔍 Снимаю слепок твоего стиля и собираю примеры...")
        my_msgs, _, recent = await self._gather_context(chat_id)

        if len(my_msgs) < 5:
            await utils.answer(status, "Мало твоих сообщений в чате, чтобы снять слепок стиля.")
            return

        prof = _extract_style_profile(my_msgs)
        tension, hits = _detect_conflict(recent[-8:])
        all_data = self.db.get(self.strings("name"), "profiles", {})
        all_data[str(chat_id)] = prof
        self.db.set(self.strings("name"), "profiles", all_data)

        body = (
            f"📊 <b>Сообщений в слепке:</b> <code>{prof['count']}</code> (примеров: <code>{len(prof['samples'])}</code>)\n"
            f"📏 <b>Средняя длина:</b> <code>{prof['avg_len']}</code> симв. (~<code>{prof['avg_words']}</code> сл.)\n"
            f"🔡 <b>С маленькой буквы:</b> <code>{prof['lower_ratio']}%</code>\n"
            f"🚫 <b>Без точки в конце:</b> <code>{prof['no_dot_ratio']}%</code>\n"
            f"🙂 <b>Скобки «)» / эмодзи:</b> <code>{prof['paren_smile_ratio']}%</code> / <code>{prof['emoji_ratio']}%</code>\n"
            f"💬 <b>Твои частые слова:</b> <code>{', '.join(prof['top_words'][:8]) or '—'}</code>\n"
            f"🗣 <b>Твой сленг:</b> <code>{', '.join(prof['slang']) or '—'}</code>\n"
            f"💞 <b>Твои ласковые слова:</b> <code>{', '.join(prof['endearments']) or '—'}</code>\n"
            f"🌡 <b>Напряжение:</b> <code>{tension}/10</code>"
            + (f" (<code>{', '.join(hits)}</code>)" if hits else "")
        )
        await utils.answer(
            status,
            _box("СЛЕПОК ТВОЕГО СТИЛЯ 🧠", "Без готовых шаблонов — только твоя база", body, "Авторежим: <code>.autostyle</code>"),
        )

    @loader.command()
    async def replyme(self, message: Message):
        """Сгенерировать ответ в твоём стиле: .replyme [твоя мысль/подсказка]"""
        chat_id = utils.get_chat_id(message)
        hint = utils.get_args_raw(message).strip()
        status = await utils.answer(message, "✍️ Собираю фразу в твоём стиле...")

        my_msgs, other_msgs, recent = await self._gather_context(chat_id)
        profiles = self.db.get(self.strings("name"), "profiles", {})
        prof = profiles.get(str(chat_id)) or _extract_style_profile(my_msgs)
        tension, _ = _detect_conflict(recent[-8:])

        engine_name, variants = await self._generate_variants(
            prof, recent, other_msgs, tension, hint, force_peace=False
        )
        formatted = "\n\n".join(f"<b>{i}.</b> <code>{utils.escape_html(v)}</code>" for i, v in enumerate(variants, 1))
        await utils.answer(
            status,
            _box("В ТВОЁМ СТИЛЕ ✍️", engine_name, formatted, "Отправить вариант: <code>.sendme 1</code>"),
        )
        self.db.set(self.strings("name"), f"last_variants_{chat_id}", variants)

    @loader.command()
    async def peaceme(self, message: Message):
        """Сгенерировать фразы для примирения в твоём стиле: .peaceme [твоя мысль]"""
        chat_id = utils.get_chat_id(message)
        hint = utils.get_args_raw(message).strip()
        status = await utils.answer(message, "🕊 Собираю фразы примирения в твоём стиле...")

        my_msgs, other_msgs, recent = await self._gather_context(chat_id)
        profiles = self.db.get(self.strings("name"), "profiles", {})
        prof = profiles.get(str(chat_id)) or _extract_style_profile(my_msgs)
        tension, hits = _detect_conflict(recent[-10:])

        engine_name, variants = await self._generate_variants(
            prof, recent, other_msgs, max(tension, 6), hint, force_peace=True
        )
        phrases = "\n".join(f"• <code>{utils.escape_html(v)}</code>" for v in variants)
        triggers = f"<code>{', '.join(hits)}</code>" if hits else "напряжение в диалоге"
        body = (
            f"🌡 <b>Напряжение:</b> <code>{max(tension, 5)}/10</code> • {triggers}\n\n"
            f"<b>Варианты в твоей манере:</b>\n{phrases}"
        )
        await utils.answer(
            status,
            _box("ПРИМИРЕНИЕ В ТВОЁМ СТИЛЕ 🕊", engine_name, body, "Отправить вариант: <code>.sendme 1</code> (или 2 / 3)"),
        )
        self.db.set(self.strings("name"), f"last_variants_{chat_id}", variants)

    @loader.command()
    async def sendme(self, message: Message):
        """Отправить в чат выбранный вариант (1, 2 или 3)"""
        chat_id = utils.get_chat_id(message)
        arg = utils.get_args_raw(message).strip()
        variants = self.db.get(self.strings("name"), f"last_variants_{chat_id}", [])

        if not variants:
            await utils.answer(message, "Сначала вызови <code>.replyme</code> или <code>.peaceme</code>.")
            return

        idx = int(arg) - 1 if arg.isdigit() else 0
        if idx < 0 or idx >= len(variants):
            idx = 0

        await utils.answer(message, variants[idx])

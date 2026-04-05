import json, os, logging, functools, hashlib, asyncio
from datetime import datetime, timedelta
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, ReplyKeyboardRemove, InputMediaPhoto
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

# ── НАСТРОЙКИ ──────────────────────────────────────────────────────────────
SERVICE_NAME   = "MasterConfig"
TOKEN          = "8757944204:AAEGNqZfekDbM7sPHDj0M1ibjUnFodCZ66A"
ADMIN_ID       = 1655052064
MY_CONTACT     = "@mrbr4z"
MY_SERVICE_PRICE = 500
MAX_GB         = 1536
MAX_DEVICES    = 15
YOOMONEY_SUB   = "https://yoomoney.ru/transfer/quickpay?requestId=353636323133393934335f32373736336333646337323762353662323831333761616433633130653534646466633866653231"
YOOMONEY_VPS   = "https://yoomoney.ru/transfer/quickpay?requestId=353636323134363833325f33363930643366346462313266393533396564626331396234636638373236383262303236663534"
# ───────────────────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO)

# ── СОСТОЯНИЯ ──────────────────────────────────────────────────────────────
(
    MAIN_MENU,
    VPN_CHOICE, MY_SERVICES,
    SUB_TYPE, SUB_CONFIG, SUB_GB_INPUT, SUB_SUMMARY, SUB_DIGITS,
    VPN_TYPE, RU_PROVIDER, RU_CONFIG, FOREIGN_PROVIDER, FOREIGN_CONFIG, VPS_SUMMARY,
    RENEW_DIGITS, UPGRADE_DIGITS,
    ADMIN_MENU, ADMIN_ORDERS,
    ADMIN_CLOSE_SUB, ADMIN_CLOSE_VPN,
    ADMIN_PROVIDERS, ADMIN_ADD_PTYPE, ADMIN_ADD_PNAME, ADMIN_ADD_PPRICE,
    ADMIN_DEL_PROVIDER, ADMIN_EDIT_PRICE,
    ADMIN_EDIT_PROVIDER, ADMIN_EDIT_PARAM,
    ADMIN_ADD_OPT_LABEL, ADMIN_ADD_OPT_PRICE,
    ADMIN_EDIT_OPT_LABEL, ADMIN_EDIT_OPT_PRICE,
    ADMIN_SUB_SETTINGS,
) = range(33)

PARAM_NAMES = {"ram": "ОЗУ", "cpu": "CPU", "disk": "Диск"}

# ── ФОТО ───────────────────────────────────────────────────────────────────
PHOTOS = {
    "welcome":          "images/welcome.jpg",
    "vpn_choice":       "images/vpn_choice.jpg",
    "sub_type":         "images/sub_type.jpg",
    "sub_config":       "images/sub_config.jpg",
    "sub_summary":      "images/sub_summary.jpg",
    "vpn_type":         "images/vpn_type.jpg",
    "ru_provider":      "images/ru_provider.jpg",
    "foreign_provider": "images/foreign_provider.jpg",
    "config":           "images/config.jpg",
    "vps_summary":      "images/summary.jpg",
    "about":            "images/about.jpg",
    "instruction":      "images/instruction.jpg",
    "my_sub":           "images/my_sub.jpg",
    "my_own_vpn":       "images/my_own_vpn.jpg",
    "admin_menu":       "images/admin_menu.jpg",
    "admin_orders":     "images/admin_orders.jpg",
}

# ── АНТИСПАМ ───────────────────────────────────────────────────────────────
def no_spam(func):
    @functools.wraps(func)
    async def wrapper(update, context):
        if context.user_data.get("_busy"):
            if update.callback_query:
                try: await update.callback_query.answer()
                except: pass
            return
        context.user_data["_busy"] = True
        try:
            return await func(update, context)
        finally:
            context.user_data["_busy"] = False
    return wrapper

# ── ХРАНИЛИЩЕ ──────────────────────────────────────────────────────────────
DEFAULT_SUB = {
    "base_gb": 50, "base_devices": 1,
    "base_price_whitelist": 200, "base_price_normal": 150,
    "price_per_10gb": 30, "price_per_device": 50, "price_unlimited": 500,
}

def _load(path, default):
    if not os.path.exists(path):
        _save(path, default); return default
    with open(path, encoding="utf-8") as f: return json.load(f)

def _save(path, data):
    with open(path, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)

def load_data():
    d = _load("data.json", {"subscription": DEFAULT_SUB.copy(), "providers": _default_providers(), "service_price": MY_SERVICE_PRICE})
    for k, v in DEFAULT_SUB.items():
        d["subscription"].setdefault(k, v)
    return d

def save_data(d): _save("data.json", d)

def load_orders():    return _load("orders.json", [])
def save_orders(o):  _save("orders.json", o)
def load_reviews():  return _load("reviews.json", [])
def save_reviews(r): _save("reviews.json", r)
def load_known():    return _load("known_users.json", [])
def save_known(u):   _save("known_users.json", u)
def load_refs():     return _load("referrals.json", {})
def save_refs(r):    _save("referrals.json", r)

def _default_providers():
    return {
        "ru": [{"id":"ru1","name":"TimeWeb (RU)","base_price":200,"configs":{"ram":[{"label":"1 GB","price":0},{"label":"2 GB","price":100}],"cpu":[{"label":"1 vCPU","price":0},{"label":"2 vCPU","price":150}],"disk":[{"label":"20 GB SSD","price":0},{"label":"40 GB SSD","price":100}]}}],
        "foreign": [{"id":"f1","name":"Hetzner (DE)","base_price":350,"configs":{"ram":[{"label":"2 GB","price":0},{"label":"4 GB","price":150}],"cpu":[{"label":"2 vCPU","price":0},{"label":"4 vCPU","price":200}],"disk":[{"label":"40 GB SSD","price":0},{"label":"80 GB SSD","price":150}]}}],
    }

def next_oid():
    orders = load_orders()
    return 1 if not orders else max(o["id"] for o in orders) + 1

def find_provider(db, ptype, pid):
    return next((p for p in db["providers"][ptype] if p["id"] == pid), None)

def get_ref_code(uid):
    refs = load_refs()
    key = str(uid)
    if key not in refs:
        code = hashlib.md5(str(uid).encode()).hexdigest()[:8].upper()
        refs[key] = {"code": code, "invited": [], "bonus_gb": 0}
        save_refs(refs)
    return refs[key]["code"]

def find_referrer(code):
    for uid, d in load_refs().items():
        if d.get("code","").upper() == code.upper():
            return int(uid)
    return None

def get_service_price():
    return load_data().get("service_price", MY_SERVICE_PRICE)

def calc_sub_price(ud):
    db = load_data(); sub = db["subscription"]
    base = sub["base_price_whitelist"] if ud.get("sub_type") == "whitelist" else sub["base_price_normal"]
    if ud.get("unlimited"): return base + sub["price_unlimited"] + ud.get("extra_dev", 0) * sub["price_per_device"]
    bonus = 0
    if ud.get("_uid"):
        bonus = load_refs().get(str(ud["_uid"]), {}).get("bonus_gb", 0)
    total_gb = ud.get("total_gb", sub["base_gb"])
    extra_gb = max(0, total_gb - sub["base_gb"] - bonus)
    units = (extra_gb + 9) // 10
    return base + units * sub["price_per_10gb"] + ud.get("extra_dev", 0) * sub["price_per_device"]

def calc_vps_price(ud):
    db = load_data(); total = get_service_price()
    for ptype, key in [("ru","ru_id"),("foreign","f_id")]:
        if ud.get(key):
            p = find_provider(db, ptype, ud[key])
            if p:
                total += p["base_price"]
                for param, idx in ud.get(f"{ptype}_cfg", {}).items():
                    opts = p["configs"].get(param, [])
                    if idx < len(opts): total += opts[idx]["price"]
    return total

def payment_text(amount, kind="sub"):
    card = round(amount * 1.03); ym = round(amount * 1.01)
    url = YOOMONEY_SUB if kind == "sub" else YOOMONEY_VPS
    return (
        f"━━━━━━━━━━━━━━━\n"
        f"Сумма: *{amount}₽*\n\n"
        f"• С *банковской карты* (3%): *{card}₽*\n"
        f"• С *кошелька ЮМани* (1%): *{ym}₽*\n\n"
        f"💡 При переходе по ссылке нажмите *Перевести*, введите сумму с учётом комиссии и выберите способ перевода.\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"После оплаты введи *последние 4 цифры* карты/кошелька/телефона для подтверждения:"
    ), InlineKeyboardMarkup([[InlineKeyboardButton("💜 Оплатить через YooMoney", url=url)]])

def sub_summary(ud):
    sub = load_data()["subscription"]
    t = ud.get("sub_type","normal"); dev = sub["base_devices"] + ud.get("extra_dev",0)
    gb = "♾️ Безлимит" if ud.get("unlimited") else f"{ud.get('total_gb', sub['base_gb'])} ГБ"
    tl = "Белые списки" if t=="whitelist" else "Обычный VPN"
    price = calc_sub_price(ud)
    bonus = 0
    if ud.get("_uid"): bonus = load_refs().get(str(ud["_uid"]),{}).get("bonus_gb",0)
    lines = [f"📊 *Конфигурация подписки*\n", f"🛡 Тип: {tl}", f"📦 Трафик: {gb}", f"📱 Устройств: {dev}"]
    if bonus > 0: lines.append(f"🎁 Бонус от рефералов: +{bonus} ГБ")
    lines += ["", "━━━━━━━━━━━━━━━", f"💵 Стоимость: *{price}₽/мес*", f"\n📬 {MY_CONTACT}"]
    return "\n".join(lines)

def vps_summary(ud):
    db = load_data(); sp = get_service_price()
    lines = ["📊 *Конфигурация сервера*\n"]
    vt = "Белые списки (2 сервера)" if ud.get("vpn_type")=="whitelist" else "Обычный VPN (1 сервер)"
    lines.append(f"🛡 Тип: {vt}\n")
    for ptype, key, flag in [("ru","ru_id","🇷🇺"),("foreign","f_id","🌍")]:
        if ud.get(key):
            p = find_provider(db, ptype, ud[key])
            if p:
                lines.append(f"{flag} *{p['name']}* (база: {p['base_price']}₽/мес)")
                rl=cl=""
                for param, idx in ud.get(f"{ptype}_cfg",{}).items():
                    opts = p["configs"].get(param,[])
                    if idx < len(opts):
                        o = opts[idx]; ext = f" (+{o['price']}₽)" if o["price"] else " (включено)"
                        lines.append(f"   {PARAM_NAMES.get(param,param)}: {o['label']}{ext}")
                        if param=="ram": rl=o["label"]
                        if param=="cpu": cl=o["label"]
                lines.append("")
    srv = calc_vps_price(ud) - sp
    lines += ["━━━━━━━━━━━━━━━", f"💰 Серверы/мес: {srv}₽", f"🔧 Настройка (разово): {sp}₽", f"💵 Итого первый месяц: {calc_vps_price(ud)}₽", f"\n📬 {MY_CONTACT}"]
    return "\n".join(lines)

def order_detail(o):
    cfg = o.get("config",{}); kind = o.get("order_kind","")
    name = o.get("first_name") or f"@{o.get('username','')}" or str(o["user_id"])
    lines = [f"📋 *Заказ #{o['id']} — {kind}*", f"👤 {name}  @{o.get('username','?')}  ID:`{o['user_id']}`", f"📅 {o['date']}", ""]
    if cfg.get("type")=="subscription":
        tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
        gb = "♾️ Безлимит" if cfg.get("unlimited") else f"{cfg.get('total_gb','?')} ГБ"
        lines += [f"🛡 {tl}", f"📦 {gb}", f"📱 {cfg.get('total_devices','?')} уст.", f"💰 {cfg.get('price','?')}₽/мес"]
        if o.get("payment_digits"): lines.append(f"💳 4 цифры: *{o['payment_digits']}*")
    elif cfg.get("type")=="own_vpn":
        tl = "Белые списки" if cfg.get("vpn_type")=="whitelist" else "Обычный VPN"
        lines.append(f"🛡 {tl}")
    return "\n".join(lines)

# ── ТЕКСТЫ ─────────────────────────────────────────────────────────────────
ABOUT_TEXT = f"""🛡 *{SERVICE_NAME} — Кто мы и что делаем*

Мы предлагаем два формата VPN:

🌐 *VPN (подписка)* — готовая подписка. Выбери тип, трафик и количество устройств. Сервер уже настроен — ты просто подключаешься.

🖥 *Свой VPN-сервер* — полностью твой сервер. Выбираешь провайдера, характеристики VPS, мы настраиваем всё с нуля на панели 3X-UI.

━━━━━━━━━━━━━━━
📦 *Что входит в «Свой VPN»?*

✅ Настройка серверов и панели 3X-UI
✅ Логин и пароль от кабинетов VPS-сервисов
✅ Ссылка и QR-код для подключения
✅ Помощь с оплатой серверов в будущем

━━━━━━━━━━━━━━━
💜 *Гарантии*

При ненадлежащем качестве услуг — *100% возврат средств*.

━━━━━━━━━━━━━━━
📬 Связь: {MY_CONTACT}"""

INSTR_SUB = f"""📋 *VPN-подписка — инструкция*

━━━━━━━━━━━━━━━
🗂 *Белые списки* — заблокированные сайты через VPN, российские напрямую. Работает в 80–85% случаев. Быстрее, экономит батарею.
🌍 *Обычный VPN* — весь трафик через VPN.

━━━━━━━━━━━━━━━
📋 *Как оформить*

1. Выбери тип, трафик и количество устройств
2. Нажми *«📩 Оформить заказ»*
3. Оплати через YooMoney
4. Введи *последние 4 цифры* карты/кошелька/телефона
5. Нажми *«✅ Отправить заказ»*

━━━━━━━━━━━━━━━
🔄 *Смена тарифа* — только ГБ, не чаще раза в 3 дня. Доплата за разницу.
♻️ *Продление* — +30 дней, через Личный кабинет.
❌ *Отмена* — средства не возвращаются (кроме некачественного сервиса).

⚠️ Одна активная подписка каждого типа одновременно.

━━━━━━━━━━━━━━━
📬 Вопросы: {MY_CONTACT}"""

INSTR_VPS = f"""🖥 *Свой VPN-сервер — инструкция*

━━━━━━━━━━━━━━━
📋 *Как оформить*

1. Выбери тип VPN и провайдеров
2. Настрой характеристики VPS
3. Оформи заказ и оплати настройку
4. Я настрою 3X-UI и передам доступы

━━━━━━━━━━━━━━━
📊 *Мощность сервера*

🖥 1 vCPU + 1 GB — до 5 подключений
🖥 2 vCPU + 2 GB — до 30 подключений
🖥 4 vCPU + 8 GB — 50+ подключений

━━━━━━━━━━━━━━━
💰 Серверы оплачиваются напрямую у провайдеров — помогу зарегистрировать кабинет.

━━━━━━━━━━━━━━━
📬 Вопросы: {MY_CONTACT}"""

FAQ_TEXT = f"""❓ *Частые вопросы*

━━━━━━━━━━━━━━━
*Как подключиться на iPhone/iPad?*
Скачай *Streisand* или *V2Box* из App Store. Вставь ссылку подписки.

━━━━━━━━━━━━━━━
*Как подключиться на Android?*
Скачай *v2rayNG* из Google Play. Импортируй ссылку через ➕.

━━━━━━━━━━━━━━━
*Что такое белые списки?*
Только заблокированные сайты идут через VPN, российские напрямую. Работает в 80–85% случаев.

━━━━━━━━━━━━━━━
*Почему VPN не работает?*
1. Убедись что приложение запущено
2. Переподключись
3. Проверь срок подписки в Личном кабинете
4. Напиши {MY_CONTACT}

━━━━━━━━━━━━━━━
*Трафик кончился?*
Личный кабинет → Моя подписка → Сменить тариф.

━━━━━━━━━━━━━━━
📬 Пиши: {MY_CONTACT}"""

ONBOARDING = [
    {"photo":"welcome","text":"👋 Добро пожаловать в *MasterConfig*!\n\nЯ помогу тебе настроить личный VPN.\n\nДавай расскажу как это работает — займёт меньше минуты. Нажми *Далее* 👇"},
    {"photo":"vpn_choice","text":"🌐 *Два формата VPN:*\n\n📋 *VPN-подписка* — выбираешь трафик и устройства, оплачиваешь, получаешь данные для подключения.\n\n🖥 *Свой VPN-сервер* — личный сервер только для тебя."},
    {"photo":"sub_type","text":"🗂 *Белые списки или обычный VPN?*\n\n📋 *Белые списки* — только заблокированные сайты через VPN, российские напрямую. Работает в 80–85% случаев.\n\n🌍 *Обычный VPN* — весь трафик через VPN."},
    {"photo":"instruction","text":"💳 *Как проходит оплата:*\n\n1. Выбираешь конфигурацию\n2. Нажимаешь «Оформить заказ»\n3. Оплачиваешь через YooMoney\n4. Вводишь последние 4 цифры карты\n5. Нажимаешь «Отправить заказ»\n\nВсё прозрачно 👌"},
    {"photo":"welcome","text":"🎁 *Реферальная программа:*\n\nПриглашай друзей — получайте *+10 ГБ* вместе!\n\nСсылку найдёшь в 👤 Личный кабинет → 🎁 Пригласить друга\n\nНажми *Начать* 🚀"},
]

# ── КЛАВИАТУРЫ ─────────────────────────────────────────────────────────────
def kb_main():
    return ReplyKeyboardMarkup([["🌐 VPN"], ["👤 Личный кабинет"], ["❓ FAQ", "⭐️ Отзывы"], ["💬 Поддержка"]], resize_keyboard=True)

def kb_vpn_choice():
    return ReplyKeyboardMarkup([["📋 VPN-подписка"], ["🖥 Свой VPN-сервер"], ["◀️ Назад"]], resize_keyboard=True)

def kb_my_services():
    return ReplyKeyboardMarkup([["📋 Моя подписка"], ["🖥 Мой VPN-сервер"], ["🎁 Пригласить друга"], ["◀️ Назад"]], resize_keyboard=True)

def kb_sub_type():
    return ReplyKeyboardMarkup([["📋 Белые списки"], ["🌍 Обычный VPN"], ["◀️ Назад"]], resize_keyboard=True)

def kb_vpn_type():
    return ReplyKeyboardMarkup([["📋 Белые списки (2 сервера)"], ["🌐 Обычный VPN (1 сервер)"], ["◀️ Назад"]], resize_keyboard=True)

def kb_providers(providers):
    rows = [[p["name"]] for p in providers]; rows.append(["◀️ Назад"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def kb_order():
    return ReplyKeyboardMarkup([["📩 Оформить заказ"], ["🔄 Начать заново"]], resize_keyboard=True)

def kb_cancel():
    return ReplyKeyboardMarkup([["◀️ Отмена"]], resize_keyboard=True)

def kb_back():
    return ReplyKeyboardMarkup([["◀️ Назад"]], resize_keyboard=True)

def kb_admin():
    return ReplyKeyboardMarkup([["📋 Активные заказы", "📂 История заказов"], ["🏢 Провайдеры"], ["⚙️ Настройки подписки", "💰 Цена настройки"]], resize_keyboard=True)

def kb_admin_providers():
    return ReplyKeyboardMarkup([["➕ Добавить провайдера"], ["✏️ Редактировать провайдера"], ["🗑 Удалить провайдера"], ["◀️ Назад"]], resize_keyboard=True)

def kb_admin_ptype():
    return ReplyKeyboardMarkup([["🇷🇺 Российский", "🌍 Зарубежный"], ["◀️ Назад"]], resize_keyboard=True)

def build_sub_inline(ud, upgrade=False):
    sub = load_data()["subscription"]
    base_gb = sub["base_gb"]; dev = sub["base_devices"] + ud.get("extra_dev",0)
    unlimited = ud.get("unlimited",False); total_gb = ud.get("total_gb", base_gb)
    price = calc_sub_price(ud)
    gbd = "♾️ Безлимит" if unlimited else f"{total_gb} ГБ"
    rows = [
        [InlineKeyboardButton("── 📦 Трафик ──", callback_data="noop")],
        [InlineKeyboardButton("➖ 10 ГБ", callback_data="sg_minus"), InlineKeyboardButton(gbd, callback_data="noop"), InlineKeyboardButton(f"➕ 10 ГБ (+{sub['price_per_10gb']}₽)", callback_data="sg_plus")],
        [InlineKeyboardButton("✏️ Ввести вручную", callback_data="sg_manual"), InlineKeyboardButton(f"♾️ Безлимит (+{sub['price_unlimited']}₽)", callback_data="sg_unlimited")],
        [InlineKeyboardButton("── 📱 Устройства ──", callback_data="noop")],
    ]
    if upgrade:
        rows.append([InlineKeyboardButton(f"🔒 {dev} уст. (изменить нельзя)", callback_data="noop")])
        rows.append([InlineKeyboardButton(f"✅ Сменить тариф — {price}₽/мес", callback_data="sg_upgrade_done")])
    else:
        rows.append([InlineKeyboardButton("➖ 1", callback_data="sd_minus"), InlineKeyboardButton(f"{dev} уст.", callback_data="noop"), InlineKeyboardButton(f"➕ 1 (+{sub['price_per_device']}₽)", callback_data="sd_plus")])
        rows.append([InlineKeyboardButton(f"✅ Готово — {price}₽/мес", callback_data="sg_done")])
    rows.append([InlineKeyboardButton("◀️ Назад", callback_data="sg_back")])
    return InlineKeyboardMarkup(rows)

def build_vps_inline(p, sel, prefix, back_cb, done_cb):
    rows = []
    for param in ["ram","cpu","disk"]:
        opts = p["configs"].get(param,[])
        cur = sel.get(param,0)
        rows.append([InlineKeyboardButton(f"── {PARAM_NAMES[param]} ──", callback_data="noop")])
        for i, o in enumerate(opts):
            chk = "✅ " if i==cur else ""
            ext = f" (+{o['price']}₽)" if o["price"] else " (включено)"
            rows.append([InlineKeyboardButton(f"{chk}{o['label']}{ext}", callback_data=f"{prefix}{param}_{i}")])
    rows.append([InlineKeyboardButton("✔️ Подтвердить", callback_data=done_cb)])
    rows.append([InlineKeyboardButton("◀️ Назад", callback_data=back_cb)])
    return InlineKeyboardMarkup(rows)

def update_sub_inline_text(ud, upgrade=False):
    sub = load_data()["subscription"]
    t = "Белые списки" if ud.get("sub_type")=="whitelist" else "Обычный VPN"
    dev = sub["base_devices"] + ud.get("extra_dev",0)
    gb = "♾️ Безлимит" if ud.get("unlimited") else f"{ud.get('total_gb', sub['base_gb'])} ГБ"
    price = calc_sub_price(ud)
    bonus = load_refs().get(str(ud.get("_uid",0)),{}).get("bonus_gb",0)
    prefix = "🔄 Смена тарифа" if upgrade else "⚙️ Настрой подписку"
    text = f"{prefix} — {t}\n\n📦 Трафик: *{gb}*\n📱 Устройств: *{dev}*"
    if bonus>0 and not upgrade: text += f"\n🎁 Бонус: +{bonus} ГБ"
    text += f"\n💵 Итого: *{price}₽/мес*\n\nМаксимум: 1.5 ТБ, {MAX_DEVICES} уст."
    return text

# ── УТИЛИТЫ ────────────────────────────────────────────────────────────────
async def send_msg(update, context, photo_key, text, reply_markup=None, parse_mode="Markdown"):
    chat_id = update.effective_chat.id
    path = PHOTOS.get(photo_key,"")
    if path and os.path.exists(path) and len(text) <= 1024:
        with open(path,"rb") as f:
            await context.bot.send_photo(chat_id=chat_id, photo=f, caption=text, reply_markup=reply_markup, parse_mode=parse_mode)
    else:
        await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode=parse_mode)

async def send_sub_config(update, context, ud, upgrade=False):
    """Отправляет конфиг подписки: фото + inline в одном сообщении."""
    chat_id = update.effective_chat.id
    text = update_sub_inline_text(ud, upgrade)
    kb = build_sub_inline(ud, upgrade)
    path = PHOTOS.get("sub_config","")
    # Сначала убираем reply-клавиатуру
    await context.bot.send_message(chat_id=chat_id, text="\u200b", reply_markup=ReplyKeyboardRemove())
    if path and os.path.exists(path):
        with open(path,"rb") as f:
            await context.bot.send_photo(chat_id=chat_id, photo=f, caption=text, reply_markup=kb, parse_mode="Markdown")
    else:
        await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=kb, parse_mode="Markdown")

async def update_sub_config(query, ud, upgrade=False):
    text = update_sub_inline_text(ud, upgrade)
    kb = build_sub_inline(ud, upgrade)
    try:
        if query.message.photo:
            await query.edit_message_caption(caption=text, reply_markup=kb, parse_mode="Markdown")
        else:
            await query.edit_message_text(text=text, reply_markup=kb, parse_mode="Markdown")
    except: pass

def build_greeting(user, orders):
    name = user.first_name or user.username or ""
    text = f"👋 Привет, *{name}*! Добро пожаловать в *{SERVICE_NAME}*!\n\n" if name else f"👋 Добро пожаловать в *{SERVICE_NAME}*!\n\n"
    active_sub = next((o for o in orders if o["user_id"]==user.id and o["status"]=="done" and o.get("config",{}).get("type")=="subscription"), None)
    active_vpn = next((o for o in orders if o["user_id"]==user.id and o["status"]=="done" and o.get("config",{}).get("type")=="own_vpn"), None)
    if active_sub or active_vpn:
        text += "━━━━━━━━━━━━━━━\n📊 *Твои активные сервисы:*\n\n"
        if active_sub:
            cfg = active_sub.get("config",{})
            gb = "♾️ Безлимит" if cfg.get("unlimited") else f"{cfg.get('total_gb','?')} ГБ"
            tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
            exp = active_sub.get("expires_date","")
            if exp:
                try:
                    dl = max(0,(datetime.strptime(exp,"%d.%m.%Y")-datetime.now()).days)
                    es = f"до {exp} ({dl} дн.)"
                except: es = f"до {exp}"
            else: es = "срок не задан"
            text += f"📋 *VPN-подписка* — ✅ активна\n   {tl} | {gb} | {cfg.get('total_devices','?')} уст.\n   ⏳ {es}\n\n"
        if active_vpn:
            cfg = active_vpn.get("config",{})
            tl = "Белые списки" if cfg.get("vpn_type")=="whitelist" else "Обычный VPN"
            text += f"🖥 *Свой VPN-сервер* — ✅ активен\n   {tl} | Настроен: {active_vpn['date'][:10]}\n\n"
        text += "━━━━━━━━━━━━━━━\n"
    text += "Выбери нужный раздел:"
    return text

async def go_main(update, context):
    orders = load_orders()
    greeting = build_greeting(update.effective_user, orders)
    await send_msg(update, context, "welcome", greeting, reply_markup=kb_main())
    return MAIN_MENU

def ask_digits_msg(update, context, prompt):
    return context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=prompt,
        parse_mode="Markdown",
        reply_markup=kb_cancel()
    )

# ── ОНБОРДИНГ ──────────────────────────────────────────────────────────────
def kb_onboarding(step):
    total = len(ONBOARDING)
    rows = []
    if step >= total-1:
        rows.append([InlineKeyboardButton("🚀 Начать!", callback_data="ob_done")])
    else:
        rows.append([InlineKeyboardButton(f"Далее ({step+1}/{total}) →", callback_data=f"ob_{step+1}")])
    if step > 0:
        rows.append([InlineKeyboardButton("← Назад", callback_data=f"ob_{step-1}")])
    return InlineKeyboardMarkup(rows)

async def show_onboarding(chat_id, step, context, msg=None):
    s = ONBOARDING[step]; path = PHOTOS.get(s["photo"],"")
    kb = kb_onboarding(step)
    if msg:
        try:
            if msg.photo:
                with open(path,"rb") as f:
                    await msg.edit_media(InputMediaPhoto(f.read(), caption=s["text"], parse_mode="Markdown"), reply_markup=kb)
            else:
                await msg.edit_text(s["text"], reply_markup=kb, parse_mode="Markdown")
            return
        except: pass
    if path and os.path.exists(path):
        with open(path,"rb") as f:
            await context.bot.send_photo(chat_id=chat_id, photo=f, caption=s["text"], reply_markup=kb, parse_mode="Markdown")
    else:
        await context.bot.send_message(chat_id=chat_id, text=s["text"], reply_markup=kb, parse_mode="Markdown")

async def onboarding_callback(update, context):
    q = update.callback_query; await q.answer(); cb = q.data
    if cb == "ob_done":
        await q.message.delete()
        user = q.from_user; orders = load_orders()
        greeting = build_greeting(user, orders)
        await context.bot.send_message(chat_id=q.message.chat_id, text=greeting, reply_markup=kb_main(), parse_mode="Markdown")
        return
    step = int(cb.split("_")[1])
    await show_onboarding(q.message.chat_id, step, context, q.message)

# ── СТАРТ ──────────────────────────────────────────────────────────────────
async def start(update, context):
    context.user_data.clear()
    user = update.effective_user
    if user.id == ADMIN_ID:
        await send_msg(update, context, "admin_menu", "👋 Привет, Админ!", reply_markup=kb_admin())
        return ADMIN_MENU

    # Обработка реферального кода
    args = context.args
    if args:
        ref_code = args[0]
        referrer_id = find_referrer(ref_code)
        if referrer_id and referrer_id != user.id:
            refs = load_refs()
            rk = str(referrer_id); uk = str(user.id)
            if user.id not in refs.get(rk,{}).get("invited",[]):
                refs.setdefault(rk,{"code":ref_code,"invited":[],"bonus_gb":0})
                refs[rk]["invited"].append(user.id)
                refs[rk]["bonus_gb"] = refs[rk].get("bonus_gb",0) + 10
                if uk not in refs:
                    get_ref_code(user.id); refs = load_refs()
                refs[uk]["bonus_gb"] = refs.get(uk,{}).get("bonus_gb",0) + 10
                save_refs(refs)
                try:
                    await context.bot.send_message(referrer_id, f"🎉 По твоей ссылке зарегистрировался новый пользователь!\nТебе начислено *+10 ГБ* бонуса.", parse_mode="Markdown")
                except: pass
                try:
                    await context.bot.send_message(user.id, f"🎁 Тебе начислено *+10 ГБ* бонуса за переход по реферальной ссылке!\nБонус применится при оформлении подписки.", parse_mode="Markdown")
                except: pass

    # Онбординг для новых
    known = load_known()
    if user.id not in known:
        known.append(user.id); save_known(known)
        await show_onboarding(user.id, 0, context)
        return MAIN_MENU

    orders = load_orders()
    await send_msg(update, context, "welcome", build_greeting(user, orders), reply_markup=kb_main())
    return MAIN_MENU

async def auto_restart(update, context):
    context.user_data.clear()
    return await start(update, context)

# ── ГЛАВНОЕ МЕНЮ ───────────────────────────────────────────────────────────
@no_spam
async def main_menu(update, context):
    text = update.message.text; user = update.effective_user

    if text == "🌐 VPN":
        await send_msg(update, context, "vpn_choice",
            "🌐 *VPN*\n\n📋 *VPN-подписка* — готовая подписка. Быстро и просто.\n\n🖥 *Свой VPN-сервер* — личный VPS только для тебя.",
            reply_markup=kb_vpn_choice())
        return VPN_CHOICE

    if text == "👤 Личный кабинет":
        await send_msg(update, context, "my_sub", "👤 *Личный кабинет*\n\nВыбери раздел:", reply_markup=kb_my_services())
        return MY_SERVICES

    if text == "❓ FAQ":
        kb = ReplyKeyboardMarkup([["📋 VPN-подписка: инструкция"],["🖥 Свой VPN: инструкция"],["💡 Частые вопросы"],["ℹ️ О нас"],["◀️ Назад"]], resize_keyboard=True)
        await send_msg(update, context, "instruction", "❓ *FAQ*\n\nВыбери раздел:", reply_markup=kb)
        return MAIN_MENU

    if text == "📋 VPN-подписка: инструкция":
        await send_msg(update, context, "instruction", INSTR_SUB, reply_markup=kb_main()); return MAIN_MENU
    if text == "🖥 Свой VPN: инструкция":
        await send_msg(update, context, "instruction", INSTR_VPS, reply_markup=kb_main()); return MAIN_MENU
    if text == "💡 Частые вопросы":
        await send_msg(update, context, "instruction", FAQ_TEXT, reply_markup=kb_main()); return MAIN_MENU
    if text == "ℹ️ О нас":
        await send_msg(update, context, "about", ABOUT_TEXT, reply_markup=kb_main()); return MAIN_MENU

    if text == "⭐️ Отзывы":
        reviews = load_reviews()
        if not reviews:
            await send_msg(update, context, "about", "⭐️ *Отзывы*\n\nПока отзывов нет. Будь первым!", reply_markup=kb_main())
        else:
            msg = "⭐️ *Отзывы клиентов:*\n\n"
            for r in reviews[-5:][::-1]:
                stars = "⭐️"*r.get("rating",5); un = f"@{r['username']}" if r.get("username") else "Анонимно"
                msg += f"{stars} — {un}\n"
                if r.get("text"): msg += f"_{r['text']}_\n"
                msg += "\n"
            await send_msg(update, context, "about", msg, reply_markup=kb_main())
        return MAIN_MENU

    if text == "💬 Поддержка":
        await update.message.reply_text(f"💬 *Поддержка {SERVICE_NAME}*\n\nПишите напрямую: {MY_CONTACT}", parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✉️ Написать", url=f"https://t.me/{MY_CONTACT.lstrip('@')}")]])); return MAIN_MENU

    return await go_main(update, context)

# ── VPN ВЫБОР ──────────────────────────────────────────────────────────────
@no_spam
async def vpn_choice(update, context):
    text = update.message.text; ud = context.user_data
    if text == "◀️ Назад": return await go_main(update, context)
    if text == "📋 VPN-подписка":
        await send_msg(update, context, "sub_type",
            "🌐 *VPN — подписка*\n\n📋 *Белые списки* — заблокированные сайты через VPN, российские напрямую. Работает в 80–85% случаев.\n\n🌍 *Обычный VPN* — весь трафик через VPN.",
            reply_markup=kb_sub_type())
        return SUB_TYPE
    if text == "🖥 Свой VPN-сервер":
        # Запоминаем сообщение с vpn_type фото
        path = PHOTOS.get("vpn_type","")
        if path and os.path.exists(path):
            with open(path,"rb") as f:
                sent = await context.bot.send_photo(chat_id=update.effective_chat.id, photo=f, caption="🖥 *Свой VPN-сервер*\n\nВыбери тип подключения:", reply_markup=kb_vpn_type(), parse_mode="Markdown")
            ud["vpn_type_msg_id"] = sent.message_id
        else:
            await update.message.reply_text("🖥 *Свой VPN-сервер*\n\nВыбери тип подключения:", reply_markup=kb_vpn_type(), parse_mode="Markdown")
        return VPN_TYPE
    await update.message.reply_text("Выбери из кнопок.", reply_markup=kb_vpn_choice()); return VPN_CHOICE

# ── ЛИЧНЫЙ КАБИНЕТ ─────────────────────────────────────────────────────────
@no_spam
async def my_services(update, context):
    text = update.message.text; uid = update.effective_user.id
    if text == "◀️ Назад": return await go_main(update, context)

    if text == "📋 Моя подписка":
        orders = [o for o in load_orders() if o["user_id"]==uid and o.get("config",{}).get("type")=="subscription" and o["status"]=="done"]
        if not orders:
            await send_msg(update, context, "my_sub", "📋 *Подписка*\n\nНет активной подписки.\n\nОформи через *🌐 VPN → 📋 VPN-подписка*.", reply_markup=kb_my_services()); return MY_SERVICES
        msg = "📋 *Твои подписки:*\n\n"
        rows = []
        for o in orders:
            cfg = o.get("config",{})
            gb = "♾️ Безлимит" if cfg.get("unlimited") else f"{cfg.get('total_gb','?')} ГБ"
            tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
            exp = o.get("expires_date","")
            if exp:
                try: dl=max(0,(datetime.strptime(exp,"%d.%m.%Y")-datetime.now()).days); ds=f"⏳ Осталось: *{dl} дн.*"
                except: ds=f"📅 До: {exp}"
            else: ds="📅 Срок не установлен"
            msg += f"🔹 *Заказ #{o['id']}*\n   {tl} | {gb} | {cfg.get('total_devices','?')} уст.\n   {ds}\n"
            if o.get("completion_text"): msg += f"   💬 Данные:\n`{o['completion_text']}`\n"
            msg += "\n"
            rows.append([InlineKeyboardButton(f"🔄 Сменить тариф #{o['id']}", callback_data=f"upg_{o['id']}"), InlineKeyboardButton(f"♻️ Продлить #{o['id']}", callback_data=f"ren_{o['id']}")])
            rows.append([InlineKeyboardButton(f"❌ Отменить #{o['id']}", callback_data=f"csub_{o['id']}")])
        await send_msg(update, context, "my_sub", msg, reply_markup=kb_my_services())
        await context.bot.send_message(chat_id=update.effective_chat.id, text="Управление:", reply_markup=InlineKeyboardMarkup(rows))
        return MY_SERVICES

    if text == "🖥 Мой VPN-сервер":
        orders = [o for o in load_orders() if o["user_id"]==uid and o.get("config",{}).get("type")=="own_vpn" and o["status"]=="done"]
        if not orders:
            await send_msg(update, context, "my_own_vpn", "🖥 *Мой VPN*\n\nНет настроенных серверов.\n\nОформи через *🌐 VPN → 🖥 Свой VPN-сервер*.", reply_markup=kb_my_services()); return MY_SERVICES
        msg = "🖥 *Мои VPN-серверы:*\n\n"
        for o in orders:
            cfg = o.get("config",{}); tl = "Белые списки" if cfg.get("vpn_type")=="whitelist" else "Обычный VPN"
            msg += f"🔹 *Заказ #{o['id']}* — {tl}\n   📅 {o['date']}\n"
            vps = o.get("vps_data",{})
            if vps:
                if vps.get("sub_link"): msg += f"   🔗 Ссылка: `{vps['sub_link']}`\n"
                if vps.get("ru_cabinet"): msg += f"   🇷🇺 RU: `{vps['ru_cabinet']}`\n"
                if vps.get("foreign_cabinet"): msg += f"   🌍 Foreign: `{vps['foreign_cabinet']}`\n"
                if vps.get("note"): msg += f"   📝 {vps['note']}\n"
            else: msg += "   ⏳ Данные ещё не переданы\n"
            msg += "\n"
        await send_msg(update, context, "my_own_vpn", msg, reply_markup=kb_my_services()); return MY_SERVICES

    if text == "🎁 Пригласить друга":
        code = get_ref_code(uid); refs = load_refs(); rd = refs.get(str(uid),{})
        bot_user = await context.bot.get_me()
        link = f"https://t.me/{bot_user.username}?start={code}"
        await update.message.reply_text(
            f"🎁 *Реферальная программа*\n\nЗа каждого приглашённого: *+10 ГБ* тебе и другу.\n\nТвоя ссылка:\n`{link}`\n\n📊 Приглашено: *{len(rd.get('invited',[]))}* чел.\n🎁 Бонус: *{rd.get('bonus_gb',0)} ГБ*",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📤 Поделиться", url=f"https://t.me/share/url?url={link}&text=Крутой+VPN!")]]))
        return MY_SERVICES

    await update.message.reply_text("Выбери из кнопок.", reply_markup=kb_my_services()); return MY_SERVICES

# ── ПОДПИСКА: ТИП ──────────────────────────────────────────────────────────
@no_spam
async def sub_type(update, context):
    text = update.message.text; ud = context.user_data
    if text == "◀️ Назад":
        await send_msg(update, context, "vpn_choice", "🌐 *VPN*\n\nВыбери формат:", reply_markup=kb_vpn_choice()); return VPN_CHOICE
    if text in ("📋 Белые списки", "🌍 Обычный VPN"):
        sub = load_data()["subscription"]
        ud.update({"sub_type":"whitelist" if text=="📋 Белые списки" else "normal", "total_gb":sub["base_gb"], "extra_dev":0, "unlimited":False, "_uid":update.effective_user.id})
        await send_sub_config(update, context, ud); return SUB_CONFIG
    await update.message.reply_text("Выбери из кнопок.", reply_markup=kb_sub_type()); return SUB_TYPE

# ── ПОДПИСКА: КОНФИГ ───────────────────────────────────────────────────────
@no_spam
async def sub_config(update, context):
    ud = context.user_data
    if update.message:
        if update.message.text == "◀️ Назад":
            await send_msg(update, context, "sub_type", "🌐 *VPN*\n\nВыбери тип:", reply_markup=kb_sub_type()); return SUB_TYPE
        return SUB_CONFIG
    q = update.callback_query; await q.answer(); cb = q.data
    sub = load_data()["subscription"]

    if cb == "sg_back":
        await q.message.delete()
        await send_msg(update, context, "sub_type", "🌐 *VPN*\n\nВыбери тип:", reply_markup=kb_sub_type()); return SUB_TYPE
    elif cb == "sg_plus":
        if not ud.get("unlimited") and ud.get("total_gb",sub["base_gb"]) + 10 <= MAX_GB:
            ud["total_gb"] = ud.get("total_gb",sub["base_gb"]) + 10
        else: await q.answer(f"Максимум {MAX_GB} ГБ", show_alert=True)
    elif cb == "sg_minus":
        if not ud.get("unlimited") and ud.get("total_gb",sub["base_gb"]) - 10 >= sub["base_gb"]:
            ud["total_gb"] -= 10
    elif cb == "sg_unlimited":
        ud["unlimited"] = not ud.get("unlimited",False)
    elif cb == "sg_manual":
        await q.message.delete()
        await send_msg(update, context, "sub_config", f"✏️ Введи количество ГБ (от {sub['base_gb']} до {MAX_GB}):", reply_markup=kb_cancel()); return SUB_GB_INPUT
    elif cb == "sd_plus":
        cap = sub["base_devices"] + ud.get("extra_dev",0)
        if cap < MAX_DEVICES: ud["extra_dev"] = ud.get("extra_dev",0) + 1
        else: await q.answer(f"Максимум {MAX_DEVICES} устройств", show_alert=True)
    elif cb == "sd_minus":
        if ud.get("extra_dev",0) > 0: ud["extra_dev"] -= 1
    elif cb == "sg_done":
        await q.message.delete()
        await send_msg(update, context, "sub_summary", sub_summary(ud), reply_markup=kb_order()); return SUB_SUMMARY
    await update_sub_config(q, ud); return SUB_CONFIG

@no_spam
async def sub_gb_input(update, context):
    ud = context.user_data; text = update.message.text
    if text == "◀️ Отмена":
        await send_sub_config(update, context, ud); return SUB_CONFIG
    try: gb = int(text.strip())
    except: await update.message.reply_text("Введи только число:", reply_markup=kb_cancel()); return SUB_GB_INPUT
    sub = load_data()["subscription"]
    if gb < sub["base_gb"]: await update.message.reply_text(f"Минимум {sub['base_gb']} ГБ:", reply_markup=kb_cancel()); return SUB_GB_INPUT
    if gb > MAX_GB: await update.message.reply_text(f"Максимум {MAX_GB} ГБ:", reply_markup=kb_cancel()); return SUB_GB_INPUT
    ud["total_gb"] = gb; ud["unlimited"] = False
    await send_sub_config(update, context, ud); return SUB_CONFIG

@no_spam
async def sub_summary_handler(update, context):
    text = update.message.text; ud = context.user_data; user = update.effective_user
    if text == "🔄 Начать заново":
        context.user_data.clear(); return await go_main(update, context)
    if text == "📩 Оформить заказ":
        # Проверка дублирования
        st = ud.get("sub_type")
        existing = [o for o in load_orders() if o["user_id"]==user.id and o["status"]=="done" and o.get("config",{}).get("type")=="subscription" and o.get("config",{}).get("sub_type")==st]
        if existing:
            tl = "Белые списки" if st=="whitelist" else "Обычный VPN"
            await update.message.reply_text(f"⚠️ У тебя уже есть активная подписка *{tl}*.\n\nОтмени текущую в *Личном кабинете* чтобы оформить новую.", parse_mode="Markdown", reply_markup=kb_order()); return SUB_SUMMARY
        total = calc_sub_price(ud)
        ptxt, pkb = payment_text(total, "sub")
        await update.message.reply_text(f"💳 *Оплата VPN-подписки*\n\n{ptxt}", reply_markup=pkb, parse_mode="Markdown")
        await context.bot.send_message(chat_id=update.effective_chat.id, text="✏️ После оплаты введи *последние 4 цифры* карты/кошелька/телефона:", parse_mode="Markdown", reply_markup=kb_cancel())
        return SUB_DIGITS
    await update.message.reply_text("Выбери из кнопок.", reply_markup=kb_order()); return SUB_SUMMARY

@no_spam
async def sub_digits(update, context):
    text = update.message.text; ud = context.user_data; user = update.effective_user
    if text == "◀️ Отмена":
        await send_msg(update, context, "sub_summary", sub_summary(ud), reply_markup=kb_order()); return SUB_SUMMARY
    digits = text.strip().replace(" ","").replace("-","")
    if not digits.isdigit() or len(digits) != 4:
        await update.message.reply_text("⚠️ Нужно ровно *4 цифры*. Попробуй ещё раз:", parse_mode="Markdown", reply_markup=kb_cancel()); return SUB_DIGITS
    # Создаём заказ
    db_data = load_data(); sub = db_data["subscription"]
    oid = next_oid()
    order = {
        "id": oid, "order_kind": "VPN подписка",
        "user_id": user.id, "username": user.username or "", "first_name": user.first_name or "",
        "date": datetime.now().strftime("%d.%m.%Y %H:%M"), "status": "pending",
        "expires_date": "", "completion_text": "", "payment_digits": digits,
        "config": {"type":"subscription","sub_type":ud.get("sub_type"),"total_gb":ud.get("total_gb",sub["base_gb"]),"unlimited":ud.get("unlimited",False),"total_devices":sub["base_devices"]+ud.get("extra_dev",0),"price":calc_sub_price(ud)}
    }
    orders = load_orders(); orders.append(order); save_orders(orders)
    await send_msg(update, context, "welcome", f"✅ *Заказ #{oid} отправлен!*\n\nСкоро свяжусь с тобой.\n{MY_CONTACT}", reply_markup=kb_main())
    await context.bot.send_message(ADMIN_ID, f"🆕 Новый заказ *#{oid}* — VPN Подписка\n📅 {order['date']}", parse_mode="Markdown")
    context.user_data.clear(); return MAIN_MENU

# ── СВОЙ VPN ───────────────────────────────────────────────────────────────
@no_spam
async def vpn_type(update, context):
    text = update.message.text; ud = context.user_data
    if text == "◀️ Назад":
        mid = ud.pop("vpn_type_msg_id", None)
        if mid:
            try: await context.bot.delete_message(update.effective_chat.id, mid)
            except: pass
        await send_msg(update, context, "vpn_choice", "🌐 *VPN*\n\nВыбери формат:", reply_markup=kb_vpn_choice()); return VPN_CHOICE
    db = load_data()
    if text == "📋 Белые списки (2 сервера)":
        ud["vpn_type"] = "whitelist"
        await send_msg(update, context, "ru_provider", "🇷🇺 Выбери провайдера *российского* сервера:", reply_markup=kb_providers(db["providers"]["ru"])); return RU_PROVIDER
    if text == "🌐 Обычный VPN (1 сервер)":
        ud["vpn_type"] = "normal"
        await send_msg(update, context, "foreign_provider", "🌍 Выбери провайдера *зарубежного* сервера:", reply_markup=kb_providers(db["providers"]["foreign"])); return FOREIGN_PROVIDER
    await update.message.reply_text("Выбери из кнопок.", reply_markup=kb_vpn_type()); return VPN_TYPE

@no_spam
async def ru_provider(update, context):
    text = update.message.text; ud = context.user_data; db = load_data()
    if text == "◀️ Назад":
        await send_msg(update, context, "vpn_type", "🖥 Выбери тип:", reply_markup=kb_vpn_type()); return VPN_TYPE
    p = next((x for x in db["providers"]["ru"] if x["name"]==text), None)
    if not p: await update.message.reply_text("Выбери из списка.", reply_markup=kb_providers(db["providers"]["ru"])); return RU_PROVIDER
    ud["ru_id"] = p["id"]; ud["ru_cfg"] = {"ram":0,"cpu":0,"disk":0}
    await send_msg(update, context, "config", f"🇷🇺 *{p['name']}* — выбери характеристики:", reply_markup=kb_back())
    await update.effective_message.reply_text("👇 Конфигурация:", reply_markup=build_vps_inline(p, ud["ru_cfg"], "rc_", "rc_back", "rc_done")); return RU_CONFIG

@no_spam
async def ru_config(update, context):
    ud = context.user_data
    if update.message:
        if update.message.text == "◀️ Назад":
            db = load_data(); await send_msg(update, context, "ru_provider", "🇷🇺 Выбери провайдера:", reply_markup=kb_providers(db["providers"]["ru"])); return RU_PROVIDER
        return RU_CONFIG
    q = update.callback_query; await q.answer(); cb = q.data; db = load_data()
    p = find_provider(db, "ru", ud.get("ru_id"))
    if not p: return RU_CONFIG
    if cb == "rc_back":
        await q.message.delete(); await send_msg(update, context, "ru_provider", "🇷🇺 Выбери провайдера:", reply_markup=kb_providers(db["providers"]["ru"])); return RU_PROVIDER
    if cb.startswith("rc_") and cb != "rc_done":
        parts = cb[3:].split("_"); ud["ru_cfg"][parts[0]] = int(parts[1])
    if cb == "rc_done":
        await q.message.delete(); await send_msg(update, context, "foreign_provider", "🌍 Выбери провайдера *зарубежного* сервера:", reply_markup=kb_providers(db["providers"]["foreign"])); return FOREIGN_PROVIDER
    try: await q.edit_message_reply_markup(reply_markup=build_vps_inline(p, ud["ru_cfg"], "rc_", "rc_back", "rc_done"))
    except: pass
    return RU_CONFIG

@no_spam
async def foreign_provider(update, context):
    text = update.message.text; ud = context.user_data; db = load_data()
    if text == "◀️ Назад":
        if ud.get("vpn_type") == "whitelist" and ud.get("ru_id"):
            p = find_provider(db,"ru",ud["ru_id"])
            if p:
                await send_msg(update, context, "config", f"🇷🇺 *{p['name']}*:", reply_markup=kb_back())
                await update.effective_message.reply_text("👇", reply_markup=build_vps_inline(p, ud.get("ru_cfg",{}), "rc_", "rc_back", "rc_done")); return RU_CONFIG
        await send_msg(update, context, "vpn_type", "🖥 Выбери тип:", reply_markup=kb_vpn_type()); return VPN_TYPE
    p = next((x for x in db["providers"]["foreign"] if x["name"]==text), None)
    if not p: await update.message.reply_text("Выбери из списка.", reply_markup=kb_providers(db["providers"]["foreign"])); return FOREIGN_PROVIDER
    ud["f_id"] = p["id"]; ud["f_cfg"] = {"ram":0,"cpu":0,"disk":0}
    await send_msg(update, context, "config", f"🌍 *{p['name']}* — выбери характеристики:", reply_markup=kb_back())
    await update.effective_message.reply_text("👇", reply_markup=build_vps_inline(p, ud["f_cfg"], "fc_", "fc_back", "fc_done")); return FOREIGN_CONFIG

@no_spam
async def foreign_config(update, context):
    ud = context.user_data
    if update.message:
        if update.message.text == "◀️ Назад":
            db = load_data(); await send_msg(update, context, "foreign_provider", "🌍 Выбери провайдера:", reply_markup=kb_providers(db["providers"]["foreign"])); return FOREIGN_PROVIDER
        return FOREIGN_CONFIG
    q = update.callback_query; await q.answer(); cb = q.data; db = load_data()
    p = find_provider(db,"foreign",ud.get("f_id"))
    if not p: return FOREIGN_CONFIG
    if cb == "fc_back":
        await q.message.delete(); await send_msg(update, context, "foreign_provider", "🌍 Выбери провайдера:", reply_markup=kb_providers(db["providers"]["foreign"])); return FOREIGN_PROVIDER
    if cb.startswith("fc_") and cb != "fc_done":
        parts = cb[3:].split("_"); ud["f_cfg"][parts[0]] = int(parts[1])
    if cb == "fc_done":
        await q.message.delete(); await send_msg(update, context, "vps_summary", vps_summary(ud), reply_markup=kb_order()); return VPS_SUMMARY
    try: await q.edit_message_reply_markup(reply_markup=build_vps_inline(p, ud["f_cfg"], "fc_", "fc_back", "fc_done"))
    except: pass
    return FOREIGN_CONFIG

@no_spam
async def vps_summary_handler(update, context):
    text = update.message.text; ud = context.user_data; user = update.effective_user
    if text == "🔄 Начать заново":
        context.user_data.clear(); return await go_main(update, context)
    if text == "📩 Оформить заказ":
        sp = get_service_price(); ptxt, pkb = payment_text(sp, "vps")
        await update.message.reply_text(
            f"💳 *Оплата настройки VPN-сервера*\n\n{ptxt}\n\n🖥 VPS-серверы оплачиваются напрямую у провайдеров — помогу с регистрацией.",
            reply_markup=pkb, parse_mode="Markdown")
        # Для VPS не нужны 4 цифры — создаём заказ сразу
        oid = next_oid()
        order = {
            "id":oid,"order_kind":"Свой VPN-сервер",
            "user_id":user.id,"username":user.username or "","first_name":user.first_name or "",
            "date":datetime.now().strftime("%d.%m.%Y %H:%M"),"status":"pending",
            "completion_text":"","vps_data":{},
            "config":{"type":"own_vpn","vpn_type":ud.get("vpn_type"),"ru_id":ud.get("ru_id"),"ru_cfg":ud.get("ru_cfg"),"f_id":ud.get("f_id"),"f_cfg":ud.get("f_cfg")}
        }
        orders = load_orders(); orders.append(order); save_orders(orders)
        await send_msg(update, context, "welcome", f"✅ *Заказ #{oid} оформлен!*\n\nСкоро свяжусь с тобой.\n{MY_CONTACT}", reply_markup=kb_main())
        await context.bot.send_message(ADMIN_ID, f"🆕 Новый заказ *#{oid}* — Свой VPN\n📅 {order['date']}", parse_mode="Markdown")
        context.user_data.clear(); return MAIN_MENU
    await update.message.reply_text("Выбери из кнопок.", reply_markup=kb_order()); return VPS_SUMMARY

# ── ПРОДЛЕНИЕ ПОДПИСКИ (пользователь) ─────────────────────────────────────
async def renew_sub_callback(update, context):
    """Кнопка ♻️ Продлить — показываем подтверждение."""
    q = update.callback_query; await q.answer()
    oid = int(q.data.split("_")[1]); uid = q.from_user.id
    order = next((o for o in load_orders() if o["id"]==oid and o["user_id"]==uid), None)
    if not order: await q.answer("Заказ не найден.", show_alert=True); return
    cfg = order.get("config",{}); price = cfg.get("price",0)
    gb = "♾️ Безлимит" if cfg.get("unlimited") else f"{cfg.get('total_gb','?')} ГБ"
    tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Да, продлить", callback_data=f"renconf_{oid}")],[InlineKeyboardButton("◀️ Назад", callback_data=f"renabort_{oid}")]])
    await q.edit_message_text(f"♻️ *Продление подписки #{oid}*\n\nТип: {tl}\nТрафик: {gb}\nСтоимость: *{price}₽/мес*\n\nПродолжить?", reply_markup=kb, parse_mode="Markdown")

async def renew_confirm_callback(update, context):
    """Подтверждение продления — показываем оплату и переходим в RENEW_DIGITS."""
    q = update.callback_query; await q.answer(); cb = q.data; uid = q.from_user.id
    if cb.startswith("renabort_"):
        oid = int(cb.split("_")[1])
        order = next((o for o in load_orders() if o["id"]==oid), None)
        if order:
            cfg = order.get("config",{}); tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"🔄 Сменить тариф #{oid}", callback_data=f"upg_{oid}"),InlineKeyboardButton(f"♻️ Продлить #{oid}", callback_data=f"ren_{oid}")],[InlineKeyboardButton(f"❌ Отменить #{oid}", callback_data=f"csub_{oid}")]])
            await q.edit_message_text("Выбери действие:", reply_markup=kb)
        return

    oid = int(cb.split("_")[1])
    order = next((o for o in load_orders() if o["id"]==oid and o["user_id"]==uid), None)
    if not order: await q.answer("Заказ не найден.", show_alert=True); return
    cfg = order.get("config",{}); price = cfg.get("price",0)
    ptxt, pkb = payment_text(price, "sub")
    context.user_data["renew_oid"] = oid
    await q.edit_message_text(f"♻️ *Продление подписки #{oid}*\n\n{ptxt}", reply_markup=pkb, parse_mode="Markdown")
    await context.bot.send_message(chat_id=q.message.chat_id, text="✏️ Введи *последние 4 цифры* для подтверждения:", parse_mode="Markdown", reply_markup=kb_cancel())
    return RENEW_DIGITS

@no_spam
async def renew_digits(update, context):
    text = update.message.text; user = update.effective_user
    oid = context.user_data.get("renew_oid")
    if text == "◀️ Отмена":
        context.user_data.pop("renew_oid", None)
        return await go_main(update, context)
    digits = text.strip().replace(" ","").replace("-","")
    if not digits.isdigit() or len(digits) != 4:
        await update.message.reply_text("⚠️ Нужно ровно *4 цифры*:", parse_mode="Markdown", reply_markup=kb_cancel()); return RENEW_DIGITS
    if not oid:
        return await go_main(update, context)
    parent = next((o for o in load_orders() if o["id"]==oid), None)
    if not parent: return await go_main(update, context)
    cfg = parent.get("config",{}); new_oid = next_oid()
    gb = "♾️ Безлимит" if cfg.get("unlimited") else f"{cfg.get('total_gb','?')} ГБ"
    tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
    new_order = {
        "id":new_oid,"order_kind":f"Продление подписки #{oid}",
        "user_id":user.id,"username":user.username or "","first_name":user.first_name or "",
        "date":datetime.now().strftime("%d.%m.%Y %H:%M"),"status":"pending",
        "expires_date":"","completion_text":"","payment_digits":digits,"renew_for":oid,
        "config":dict(cfg)
    }
    orders = load_orders(); orders.append(new_order); save_orders(orders)
    await send_msg(update, context, "welcome", f"✅ *Заявка на продление #{new_oid} отправлена!*\n\nСкоро свяжусь.\n{MY_CONTACT}", reply_markup=kb_main())
    await context.bot.send_message(ADMIN_ID, f"♻️ *Продление #{new_oid}* (для #{oid})\n👤 @{user.username or 'без username'} (ID:`{user.id}`)\n📅 {new_order['date']}\n{tl} | {gb}\n💳 Цифры: *{digits}*", parse_mode="Markdown")
    context.user_data.pop("renew_oid", None); return MAIN_MENU

# ── СМЕНА ТАРИФА (пользователь) ────────────────────────────────────────────
async def upgrade_sub_callback(update, context):
    q = update.callback_query; await q.answer()
    oid = int(q.data.split("_")[1]); uid = q.from_user.id
    order = next((o for o in load_orders() if o["id"]==oid and o["user_id"]==uid), None)
    if not order: await q.answer("Заказ не найден.", show_alert=True); return
    # Кулдаун 3 дня
    last = order.get("last_upgrade_date","")
    if last:
        try:
            since = (datetime.now() - datetime.strptime(last,"%d.%m.%Y %H:%M")).total_seconds()/86400
            if since < 3:
                h = int((3-since)*24); await q.answer(f"Сменить тариф можно раз в 3 дня. Осталось ~{h} ч.", show_alert=True); return
        except: pass
    cfg = order.get("config",{})
    ud = {"sub_type":cfg.get("sub_type"),"total_gb":cfg.get("total_gb",50),"unlimited":cfg.get("unlimited",False),"extra_dev":cfg.get("total_devices",1)-1,"_uid":uid,"_upg_oid":oid}
    context.bot_data.setdefault("upgrade_sessions",{})[uid] = ud
    tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
    gb = "♾️ Безлимит" if ud["unlimited"] else f"{ud['total_gb']} ГБ"
    text = f"🔄 *Смена тарифа — заказ #{oid}*\n\nТип: {tl}\nТекущий трафик: *{gb}*\nУстройств: *{cfg.get('total_devices',1)}* (изменить нельзя)\n\nВыбери новый объём трафика:"
    await q.edit_message_text(text, reply_markup=build_sub_inline(ud, upgrade=True), parse_mode="Markdown")

async def upgrade_sub_done_callback(update, context):
    q = update.callback_query; await q.answer(); cb = q.data; uid = q.from_user.id
    sessions = context.bot_data.get("upgrade_sessions",{}); ud = sessions.get(uid)

    if cb in ("sg_plus","sg_minus","sg_unlimited"):
        if not ud: await q.answer("Сессия истекла.", show_alert=True); return
        sub = load_data()["subscription"]; base = sub["base_gb"]
        if cb=="sg_plus" and not ud.get("unlimited") and ud.get("total_gb",base)+10<=MAX_GB: ud["total_gb"]+=10
        elif cb=="sg_minus" and not ud.get("unlimited") and ud.get("total_gb",base)-10>=base: ud["total_gb"]-=10
        elif cb=="sg_unlimited": ud["unlimited"] = not ud.get("unlimited",False)
        sessions[uid] = ud
        await update_sub_config(q, ud, upgrade=True); return

    if cb == "sg_back":
        sessions.pop(uid, None); await q.edit_message_reply_markup(reply_markup=None)
        if ud:
            oid = ud.get("_upg_oid"); order = next((o for o in load_orders() if o["id"]==oid), None) if oid else None
            if order:
                cfg = order.get("config",{}); tl = "Белые списки" if cfg.get("sub_type")=="whitelist" else "Обычный VPN"
                kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"🔄 Сменить тариф #{oid}", callback_data=f"upg_{oid}"),InlineKeyboardButton(f"♻️ Продлить #{oid}", callback_data=f"ren_{oid}")],[InlineKeyboardButton(f"❌ Отменить #{oid}", callback_data=f"csub_{oid}")]])
                await q.edit_message_text("Выбери действие:", reply_markup=kb)
        return

    if cb == "sg_upgrade_done":
        if not ud: await q.answer("Сессия истекла.", show_alert=True); return
        oid = ud.get("_upg_oid"); new_price = calc_sub_price(ud)
        order = next((o for o in load_orders() if o["id"]==oid), None)
        old_price = order.get("config",{}).get("price",0) if order else 0
        diff = new_price - old_price
        gb = "♾️ Безлимит" if ud.get("unlimited") else f"{ud.get('total_gb',50)} ГБ"
        # Сохраняем pending_upgrade
        if order:
            order["pending_upgrade"] = {"total_gb":ud.get("total_gb",50),"unlimited":ud.get("unlimited",False),"new_price":new_price,"diff":diff}
            order["last_upgrade_date"] = datetime.now().strftime("%d.%m.%Y %H:%M")
            save_orders([o if o["id"]!=oid else order for o in load_orders()])
        # Сохраняем в user_data для ввода цифр
        context.user_data["upg_oid"] = oid; context.user_data["upg_price"] = new_price; context.user_data["upg_diff"] = diff; context.user_data["upg_gb"] = gb
        sessions.pop(uid, None)
        ptxt, pkb = payment_text(diff, "sub") if diff > 0 else ("Доплата не требуется.", None)
        await q.edit_message_text(f"🔄 *Смена тарифа #{oid}*\n\nНовый трафик: *{gb}*\nНовая цена: *{new_price}₽/мес*\n\n{ptxt}", reply_markup=pkb, parse_mode="Markdown")
        await context.bot.send_message(chat_id=q.message.chat_id, text="✏️ Введи *последние 4 цифры* для подтверждения:", parse_mode="Markdown", reply_markup=kb_cancel())
        return UPGRADE_DIGITS

@no_spam
async def upgrade_digits(update, context):
    text = update.message.text; user = update.effective_user
    oid = context.user_data.get("upg_oid"); diff = context.user_data.get("upg_diff",0)
    new_price = context.user_data.get("upg_price",0); gb = context.user_data.get("upg_gb","?")
    if text == "◀️ Отмена":
        for k in ("upg_oid","upg_price","upg_diff","upg_gb"): context.user_data.pop(k,None)
        return await go_main(update, context)
    digits = text.strip().replace(" ","").replace("-","")
    if not digits.isdigit() or len(digits) != 4:
        await update.message.reply_text("⚠️ Нужно ровно *4 цифры*:", parse_mode="Markdown", reply_markup=kb_cancel()); return UPGRADE_DIGITS
    if not oid: return await go_main(update, context)
    for k in ("upg_oid","upg_price","upg_diff","upg_gb"): context.user_data.pop(k,None)
    await send_msg(update, context, "welcome", f"✅ *Запрос на смену тарифа отправлен!*\n\nПосле подтверждения оплаты я применю изменения.\n{MY_CONTACT}", reply_markup=kb_main())
    order = next((o for o in load_orders() if o["id"]==oid), None)
    tl = "Белые списки" if (order or {}).get("config",{}).get("sub_type")=="whitelist" else "Обычный VPN"
    apply_kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Применить смену тарифа", callback_data=f"apply_upg_{oid}")]])
    await context.bot.send_message(ADMIN_ID, f"🔄 *Смена тарифа — заказ #{oid}*\n👤 @{user.username or 'без username'} (ID:`{user.id}`)\n{tl} | Новый трафик: {gb} | {new_price}₽/мес\nДоплата: {diff}₽\n💳 Цифры: *{digits}*\n\nПосле оплаты нажми кнопку:", reply_markup=apply_kb, parse_mode="Markdown")
    return MAIN_MENU

# ── ОТМЕНА ПОДПИСКИ (пользователь) ─────────────────────────────────────────
async def cancel_sub_callback(update, context):
    q = update.callback_query; await q.answer(); cb = q.data; uid = q.from_user.id
    if cb.startswith("csub_confirm_"):
        oid = int(cb.split("_")[-1])
        orders = load_orders(); info = ""
        for o in orders:
            if o["id"]==oid and o["user_id"]==uid and o["status"]=="done":
                tl = "Белые списки" if o.get("config",{}).get("sub_type")=="whitelist" else "Обычный VPN"
                info = f"#{oid} ({tl})"; o["status"]="cancelled"; break
        save_orders(orders)
        if info:
            await q.edit_message_reply_markup(reply_markup=None)
            await context.bot.send_message(uid, f"✅ Подписка {info} отменена.\n\nПо вопросам возврата: {MY_CONTACT}", parse_mode="Markdown")
            await context.bot.send_message(ADMIN_ID, f"❌ *Отмена подписки*\n@{q.from_user.username or 'без username'} (ID:`{uid}`)\nЗаказ: {info}", parse_mode="Markdown")
        return
    if cb.startswith("csub_abort_"):
        oid = int(cb.split("_")[-1])
        order = next((o for o in load_orders() if o["id"]==oid), None)
        if order:
            tl = "Белые списки" if order.get("config",{}).get("sub_type")=="whitelist" else "Обычный VPN"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"🔄 Сменить тариф #{oid}", callback_data=f"upg_{oid}"),InlineKeyboardButton(f"♻️ Продлить #{oid}", callback_data=f"ren_{oid}")],[InlineKeyboardButton(f"❌ Отменить #{oid}", callback_data=f"csub_{oid}")]])
            await q.edit_message_text("Выбери действие:", reply_markup=kb)
        return
    oid = int(cb.split("_")[1])
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Да, отменить", callback_data=f"csub_confirm_{oid}")],[InlineKeyboardButton("Нет, оставить", callback_data=f"csub_abort_{oid}")]])
    await q.edit_message_text(f"⚠️ *Отменить подписку #{oid}?*\n\nПри отмене средства не возвращаются.\nВозврат только при ненадлежащем качестве.", reply_markup=kb, parse_mode="Markdown")

# ── ОТЗЫВЫ ─────────────────────────────────────────────────────────────────
async def review_callback(update, context):
    q = update.callback_query; await q.answer(); cb = q.data; uid = q.from_user.id
    parts = cb.split("_")
    if parts[2] == "skip":
        await q.edit_message_reply_markup(reply_markup=None); return
    if len(parts) > 3 and parts[2]=="text" and parts[3]=="skip":
        data = context.bot_data.get("awaiting_review",{}).pop(uid, None)
        if data:
            revs = load_reviews(); revs.append({**data,"text":"","date":datetime.now().strftime("%d.%m.%Y")}); save_reviews(revs)
            stars = "⭐️"*data["rating"]
            await q.edit_message_text(f"Спасибо за оценку! {stars}\n\nТвоё мнение помогает нам стать лучше 🙏", parse_mode="Markdown")
            await context.bot.send_message(ADMIN_ID, f"⭐️ *Отзыв* — {stars}\n@{data.get('username','?')}\nЗаказ #{data.get('order_id','?')}\n(без комментария)", parse_mode="Markdown")
        return
    oid = int(parts[1]); rating = int(parts[2])
    stars = "⭐️"*rating
    context.bot_data.setdefault("awaiting_review",{})[uid] = {"order_id":oid,"rating":rating,"username":q.from_user.username or "","first_name":q.from_user.first_name or ""}
    skip_kb = InlineKeyboardMarkup([[InlineKeyboardButton("➡️ Пропустить", callback_data=f"rv_{oid}_text_skip")]])
    await q.edit_message_text(f"Ты поставил {stars}\n\nНапиши комментарий или нажми *Пропустить*:", reply_markup=skip_kb, parse_mode="Markdown")

async def review_text(update, context):
    uid = update.effective_user.id
    data = context.bot_data.get("awaiting_review",{}).pop(uid, None)
    if not data: return
    revs = load_reviews()
    revs.append({**data,"text":update.message.text.strip(),"date":datetime.now().strftime("%d.%m.%Y")})
    save_reviews(revs)
    stars = "⭐️"*data["rating"]
    await update.message.reply_text(f"Спасибо за отзыв! {stars}\n\nТвоё мнение помогает нам стать лучше 🙏", parse_mode="Markdown", reply_markup=kb_main())
    un = f"@{data['username']}" if data.get("username") else data.get("first_name","?")
    await context.bot.send_message(ADMIN_ID, f"⭐️ *Новый отзыв* — {stars}\n{un}\nЗаказ #{data.get('order_id','?')}\n💬 {data.get('text','')}", parse_mode="Markdown")

def ask_review(oid, buyer_id, context, loop):
    async def _ask():
        await asyncio.sleep(5)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⭐️1",callback_data=f"rv_{oid}_1"),InlineKeyboardButton("⭐️2",callback_data=f"rv_{oid}_2"),InlineKeyboardButton("⭐️3",callback_data=f"rv_{oid}_3"),InlineKeyboardButton("⭐️4",callback_data=f"rv_{oid}_4"),InlineKeyboardButton("⭐️5",callback_data=f"rv_{oid}_5")],[InlineKeyboardButton("Пропустить",callback_data=f"rv_{oid}_skip")]])
        try: await context.bot.send_message(buyer_id, "💬 *Как тебе сервис?*\n\nОцени качество:", reply_markup=kb, parse_mode="Markdown")
        except: pass
    asyncio.create_task(_ask())

# ── АДМИН ──────────────────────────────────────────────────────────────────
async def admin_menu(update, context):
    text = update.message.text; ud = context.user_data

    if text in ("📋 Активные заказы","📂 История заказов"):
        is_history = text == "📂 История заказов"
        orders = [o for o in load_orders() if o["status"] in ("done","cancelled")] if is_history else [o for o in load_orders() if o["status"] in ("pending","in_progress")]
        title = "📂 *История заказов:*" if is_history else "📋 *Активные заказы:*"
        if not orders:
            await send_msg(update, context, "admin_orders", f"{'История пуста.' if is_history else 'Нет активных заказов.'}", reply_markup=kb_admin()); return ADMIN_MENU
        msg = f"{title}\n\n"; rows = []
        status_map = {"pending":"⏳","in_progress":"🔄","done":"✅","cancelled":"❌"}
        for o in (sorted(orders, key=lambda x:x["id"], reverse=True)[:20] if is_history else orders):
            icon = status_map.get(o["status"],"?"); name = o.get("first_name") or o.get("username") or str(o["user_id"])
            msg += f"{icon} *#{o['id']}* [{o.get('order_kind','')}] — {name} — {o['date']}\n"
            rows.append([InlineKeyboardButton(f"🔍 #{o['id']}", callback_data=f"view_{o['id']}")])
        await send_msg(update, context, "admin_orders", msg, reply_markup=kb_admin())
        await update.message.reply_text("Выбери заказ:", reply_markup=InlineKeyboardMarkup(rows)); return ADMIN_ORDERS

    if text == "🏢 Провайдеры":
        db = load_data(); msg = "🏢 *Провайдеры:*\n\n🇷🇺 *Российские:*\n"
        for p in db["providers"]["ru"]: msg += f"  • {p['name']} — {p['base_price']}₽/мес\n"
        msg += "\n🌍 *Зарубежные:*\n"
        for p in db["providers"]["foreign"]: msg += f"  • {p['name']} — {p['base_price']}₽/мес\n"
        await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=kb_admin_providers()); return ADMIN_PROVIDERS

    if text == "⚙️ Настройки подписки":
        db = load_data(); sub = db["subscription"]
        msg = (f"⚙️ *Настройки подписки*\n\n📦 Базовый трафик: *{sub['base_gb']} ГБ*\n📱 Базовые устройства: *{sub['base_devices']} шт.*\n\n"
               f"💰 Цена (белые списки): *{sub['base_price_whitelist']}₽/мес*\n💰 Цена (обычный VPN): *{sub['base_price_normal']}₽/мес*\n\n"
               f"➕ За +10 ГБ: *{sub['price_per_10gb']}₽*\n➕ За +1 устройство: *{sub['price_per_device']}₽*\n♾️ Безлимит (доп.): *{sub['price_unlimited']}₽*")
        kb = ReplyKeyboardMarkup([["📦 Базовый трафик","📱 Базовые устройства"],["💰 Цена белые списки","💰 Цена обычный VPN"],["➕ За 10 ГБ","➕ За устройство"],["♾️ Цена безлимит"],["◀️ Назад"]], resize_keyboard=True)
        await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=kb); return ADMIN_SUB_SETTINGS

    if text == "💰 Цена настройки":
        ud["edit_field"] = "__service_price__"
        await update.message.reply_text(f"Текущая цена настройки: *{get_service_price()}₽*\n\nВведи новую:", parse_mode="Markdown", reply_markup=kb_cancel()); return ADMIN_EDIT_PRICE

    await send_msg(update, context, "admin_menu", "👋 Выбери раздел:", reply_markup=kb_admin()); return ADMIN_MENU

async def admin_orders_handler(update, context):
    q = update.callback_query; await q.answer(); cb = q.data; ud = context.user_data

    if cb.startswith("view_"):
        oid = int(cb.split("_")[1]); orders = load_orders()
        o = next((x for x in orders if x["id"]==oid), None)
        if not o: await q.answer("Заказ не найден.", show_alert=True); return ADMIN_ORDERS
        status = o.get("status",""); otype = o.get("config",{}).get("type","")
        rows = []
        if status in ("pending","in_progress"):
            if status == "pending": rows.append([InlineKeyboardButton("🔄 Взять в работу", callback_data=f"inprog_{oid}")])
            close_cb = f"closesub_{oid}_{o['user_id']}" if otype=="subscription" else f"closevpn_{oid}_{o['user_id']}"
            rows.append([InlineKeyboardButton("✅ Завершить заказ", callback_data=close_cb)])
        elif status == "done" and otype == "subscription":
            rows.append([InlineKeyboardButton("♻️ Продлить подписку", callback_data=f"arenew_{oid}_{o['user_id']}")])
            rows.append([InlineKeyboardButton("❌ Отключить подписку", callback_data=f"acancel_{oid}_{o['user_id']}")])
            if o.get("pending_upgrade"): rows.append([InlineKeyboardButton("✅ Применить смену тарифа", callback_data=f"apply_upg_{oid}")])
        rows.append([InlineKeyboardButton("◀️ Назад", callback_data="back_orders")])
        await q.edit_message_text(order_detail(o), reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown"); return ADMIN_ORDERS

    if cb == "back_orders":
        orders = [o for o in load_orders() if o["status"] in ("pending","in_progress")]
        if not orders: await q.edit_message_text("Нет активных заказов."); return ADMIN_MENU
        msg = "📋 *Активные заказы:*\n\n"; rows = []
        for o in orders:
            name = o.get("first_name") or o.get("username") or str(o["user_id"])
            msg += f"• *#{o['id']}* [{o.get('order_kind','')}] — {name} — {o['date']}\n"
            rows.append([InlineKeyboardButton(f"📋 Выполнить #{o['id']}", callback_data=f"view_{o['id']}")])
        await q.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown"); return ADMIN_ORDERS

    if cb.startswith("inprog_"):
        oid = int(cb.split("_")[1]); orders = load_orders()
        o = next((x for x in orders if x["id"]==oid), None)
        if o: o["status"]="in_progress"; save_orders(orders)
        try:
            await context.bot.send_message(o["user_id"], f"🔄 *Заказ #{oid} взят в работу!*\n\nЯ уже занимаюсь настройкой. Скоро свяжусь.\n{MY_CONTACT}", parse_mode="Markdown")
        except: pass
        await q.answer("Статус обновлён.")
        # Обновляем кнопки
        close_cb = f"closesub_{oid}_{o['user_id']}" if o.get("config",{}).get("type")=="subscription" else f"closevpn_{oid}_{o['user_id']}"
        new_kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Завершить заказ", callback_data=close_cb)],[InlineKeyboardButton("◀️ Назад", callback_data="back_orders")]])
        await q.edit_message_text(order_detail(o)+"\n\n🔄 *В работе*", reply_markup=new_kb, parse_mode="Markdown"); return ADMIN_ORDERS

    if cb.startswith("closesub_"):
        parts = cb.split("_"); oid = int(parts[1]); uid = int(parts[2])
        ud["closing_oid"] = oid; ud["closing_uid"] = uid
        await q.edit_message_reply_markup(reply_markup=None)
        await context.bot.send_message(ADMIN_ID, f"✏️ *Завершение подписки #{oid}*\n\nВведи данные для покупателя.\nСрок: +30 дней автоматически.", parse_mode="Markdown", reply_markup=kb_cancel()); return ADMIN_CLOSE_SUB

    if cb.startswith("closevpn_"):
        parts = cb.split("_"); oid = int(parts[1]); uid = int(parts[2])
        ud["closing_oid"] = oid; ud["closing_uid"] = uid
        await q.edit_message_reply_markup(reply_markup=None)
        await context.bot.send_message(ADMIN_ID, f"✏️ *Завершение VPN #{oid}*\n\nВведи данные:\n`LINK: ...`\n`RU: ...`\n`FOREIGN: ...`\n`NOTE: ...`", parse_mode="Markdown", reply_markup=kb_cancel()); return ADMIN_CLOSE_VPN

    if cb.startswith("arenew_"):
        parts = cb.split("_"); oid = int(parts[1]); uid = int(parts[2])
        orders = load_orders(); o = next((x for x in orders if x["id"]==oid), None)
        if o:
            base = o.get("expires_date","")
            try: base_dt = datetime.strptime(base,"%d.%m.%Y") if base else datetime.now(); base_dt = max(base_dt, datetime.now())
            except: base_dt = datetime.now()
            new_exp = (base_dt+timedelta(days=30)).strftime("%d.%m.%Y")
            o["expires_date"]=new_exp; o["status"]="done"; o.pop("renewal_reminder_sent",None)
            save_orders(orders)
            await q.edit_message_reply_markup(reply_markup=None)
            try: await context.bot.send_message(uid, f"♻️ *Подписка #{oid} продлена!*\n\nАктивна до: *{new_exp}*\n{MY_CONTACT}", parse_mode="Markdown")
            except: pass
            await context.bot.send_message(ADMIN_ID, f"✅ Подписка #{oid} продлена до {new_exp}")
        return ADMIN_ORDERS

    if cb.startswith("acancel_"):
        parts = cb.split("_"); oid = int(parts[1]); uid = int(parts[2])
        orders = load_orders(); o = next((x for x in orders if x["id"]==oid), None)
        if o:
            o["status"]="cancelled"; save_orders(orders)
            await q.edit_message_reply_markup(reply_markup=None)
            try: await context.bot.send_message(uid, f"❌ *Подписка #{oid} отключена.*\n{MY_CONTACT}", parse_mode="Markdown")
            except: pass
            await context.bot.send_message(ADMIN_ID, f"✅ Подписка #{oid} отключена.")
        return ADMIN_ORDERS

    if cb.startswith("apply_upg_"):
        oid = int(cb.split("_")[-1]); orders = load_orders()
        o = next((x for x in orders if x["id"]==oid), None)
        if o and "pending_upgrade" in o:
            upg = o.pop("pending_upgrade")
            o["config"]["total_gb"]=upg["total_gb"]; o["config"]["unlimited"]=upg["unlimited"]; o["config"]["price"]=upg["new_price"]
            save_orders(orders)
            gb = "♾️ Безлимит" if upg["unlimited"] else f"{upg['total_gb']} ГБ"
            await q.edit_message_reply_markup(reply_markup=None)
            try: await context.bot.send_message(o["user_id"], f"✅ *Тариф обновлён!*\n\nЗаказ #{oid}\nНовый трафик: *{gb}*\nНовая цена: *{upg['new_price']}₽/мес*\n{MY_CONTACT}", parse_mode="Markdown")
            except: pass
            await context.bot.send_message(ADMIN_ID, f"✅ Тариф #{oid} применён: {gb}, {upg['new_price']}₽/мес")
        return ADMIN_ORDERS

    return ADMIN_ORDERS

async def admin_close_sub(update, context):
    ud = context.user_data; text = update.message.text
    if text == "◀️ Отмена": await send_msg(update, context, "admin_menu", "👋 Выбери раздел:", reply_markup=kb_admin()); return ADMIN_MENU
    oid = ud.get("closing_oid"); uid = ud.get("closing_uid")
    expires = (datetime.now()+timedelta(days=30)).strftime("%d.%m.%Y")
    orders = load_orders()
    for o in orders:
        if o["id"]==oid: o["status"]="done"; o["completion_text"]=text; o["expires_date"]=expires; break
    save_orders(orders)
    # Списываем бонусные ГБ
    refs = load_refs(); rk = str(uid)
    if rk in refs and refs[rk].get("bonus_gb",0)>0:
        refs[rk]["bonus_gb"]=0; save_refs(refs)
    try:
        await context.bot.send_message(uid, f"✅ *Подписка #{oid} активирована!*\n\n📅 До: *{expires}*\n\n━━━━━━━━━━━━━━━\nДанные подключения:\n`{text}`\n━━━━━━━━━━━━━━━\n/start → *👤 Личный кабинет*\n\n{MY_CONTACT}", parse_mode="Markdown")
    except: pass
    await send_msg(update, context, "admin_menu", f"✅ Подписка #{oid} активирована до {expires}.", reply_markup=kb_admin())
    ask_review(oid, uid, context, None)
    return ADMIN_MENU

async def admin_close_vpn(update, context):
    ud = context.user_data; text = update.message.text
    if text == "◀️ Отмена": await send_msg(update, context, "admin_menu", "👋 Выбери раздел:", reply_markup=kb_admin()); return ADMIN_MENU
    oid = ud.get("closing_oid"); uid = ud.get("closing_uid")
    vps = {}
    for line in text.strip().split("\n"):
        line = line.strip()
        if line.upper().startswith("LINK:"): vps["sub_link"]=line[5:].strip()
        elif line.upper().startswith("RU:"): vps["ru_cabinet"]=line[3:].strip()
        elif line.upper().startswith("FOREIGN:"): vps["foreign_cabinet"]=line[8:].strip()
        elif line.upper().startswith("NOTE:"): vps["note"]=line[5:].strip()
    orders = load_orders()
    for o in orders:
        if o["id"]==oid: o["status"]="done"; o["completion_text"]=text; o["vps_data"]=vps; break
    save_orders(orders)
    msg = f"✅ *Твой VPN-сервер #{oid} готов!*\n\n"
    if vps.get("sub_link"): msg += f"🔗 Ссылка:\n`{vps['sub_link']}`\n\n"
    if vps.get("ru_cabinet"): msg += f"🇷🇺 Кабинет RU:\n`{vps['ru_cabinet']}`\n\n"
    if vps.get("foreign_cabinet"): msg += f"🌍 Кабинет Foreign:\n`{vps['foreign_cabinet']}`\n\n"
    if vps.get("note"): msg += f"📝 {vps['note']}\n\n"
    msg += f"/start → *🖥 Мой VPN*\n\n{MY_CONTACT}"
    try: await context.bot.send_message(uid, msg, parse_mode="Markdown")
    except: pass
    await send_msg(update, context, "admin_menu", f"✅ VPN #{oid} закрыт.", reply_markup=kb_admin())
    ask_review(oid, uid, context, None)
    return ADMIN_MENU

async def admin_sub_settings(update, context):
    text = update.message.text; ud = context.user_data
    if text == "◀️ Назад": await send_msg(update, context, "admin_menu", "👋 Выбери раздел:", reply_markup=kb_admin()); return ADMIN_MENU
    field_map = {"📦 Базовый трафик":"base_gb","📱 Базовые устройства":"base_devices","💰 Цена белые списки":"base_price_whitelist","💰 Цена обычный VPN":"base_price_normal","➕ За 10 ГБ":"price_per_10gb","➕ За устройство":"price_per_device","♾️ Цена безлимит":"price_unlimited"}
    if text in field_map:
        ud["edit_field"] = field_map[text]
        db = load_data(); cur = db["subscription"][field_map[text]]
        await update.message.reply_text(f"Текущее значение: *{cur}*\n\nВведи новое:", parse_mode="Markdown", reply_markup=kb_cancel()); return ADMIN_EDIT_PRICE
    await update.message.reply_text("Выбери параметр."); return ADMIN_SUB_SETTINGS

async def admin_edit_price(update, context):
    ud = context.user_data; text = update.message.text
    if text == "◀️ Отмена": await send_msg(update, context, "admin_menu", "👋 Выбери раздел:", reply_markup=kb_admin()); return ADMIN_MENU
    try: val = int(text.strip())
    except: await update.message.reply_text("Введи только число:"); return ADMIN_EDIT_PRICE
    db = load_data(); field = ud.pop("edit_field", None)
    if field == "__service_price__": db["service_price"]=val
    elif field: db["subscription"][field]=val
    save_data(db)
    await send_msg(update, context, "admin_menu", f"✅ Обновлено: *{val}*", reply_markup=kb_admin()); return ADMIN_MENU

async def admin_providers(update, context):
    text = update.message.text; ud = context.user_data
    if text == "◀️ Назад": await send_msg(update, context, "admin_menu", "👋 Выбери раздел:", reply_markup=kb_admin()); return ADMIN_MENU
    if text == "➕ Добавить провайдера": await update.message.reply_text("Тип провайдера?", reply_markup=kb_admin_ptype()); return ADMIN_ADD_PTYPE
    if text == "✏️ Редактировать провайдера":
        db = load_data(); rows = [[f"🇷🇺 {p['name']}"] for p in db["providers"]["ru"]] + [[f"🌍 {p['name']}"] for p in db["providers"]["foreign"]]
        rows.append(["◀️ Назад"]); await update.message.reply_text("Выбери провайдера:", reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True)); return ADMIN_EDIT_PROVIDER
    if text == "🗑 Удалить провайдера":
        db = load_data(); rows = [[f"🗑 {p['name']} (RU)"] for p in db["providers"]["ru"]] + [[f"🗑 {p['name']} (F)"] for p in db["providers"]["foreign"]]
        rows.append(["◀️ Назад"]); await update.message.reply_text("Выбери провайдера:", reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True)); return ADMIN_DEL_PROVIDER
    await update.message.reply_text("Выбери действие.", reply_markup=kb_admin_providers()); return ADMIN_PROVIDERS

async def admin_add_ptype(update, context):
    text = update.message.text; ud = context.user_data
    if text == "◀️ Назад": await update.message.reply_text("Выбери действие.", reply_markup=kb_admin_providers()); return ADMIN_PROVIDERS
    if text == "🇷🇺 Российский": ud["new_ptype"]="ru"
    elif text == "🌍 Зарубежный": ud["new_ptype"]="foreign"
    else: await update.message.reply_text("Выбери из кнопок.", reply_markup=kb_admin_ptype()); return ADMIN_ADD_PTYPE
    await update.message.reply_text("Введи название:", reply_markup=kb_cancel()); return ADMIN_ADD_PNAME

async def admin_add_pname(update, context):
    text = update.message.text
    if text == "◀️ Отмена": await send_msg(update, context, "admin_menu", "👋", reply_markup=kb_admin()); return ADMIN_MENU
    context.user_data["new_pname"] = text.strip()
    await update.message.reply_text(f"*{text.strip()}*\n\nВведи базовую цену (₽/мес):", parse_mode="Markdown", reply_markup=kb_cancel()); return ADMIN_ADD_PPRICE

async def admin_add_pprice(update, context):
    ud = context.user_data; text = update.message.text
    if text == "◀️ Отмена": await send_msg(update, context, "admin_menu", "👋", reply_markup=kb_admin()); return ADMIN_MENU
    try: price = int(text.strip())
    except: await update.message.reply_text("Только число:"); return ADMIN_ADD_PPRICE
    db = load_data(); pt = ud["new_ptype"]; name = ud["new_pname"]
    ids = [p["id"] for p in db["providers"][pt]]
    new_id = f"{pt[0]}{len(ids)+1}"
    while new_id in ids: new_id += "x"
    db["providers"][pt].append({"id":new_id,"name":name,"base_price":price,"configs":{"ram":[{"label":"1 GB","price":0},{"label":"2 GB","price":100}],"cpu":[{"label":"1 vCPU","price":0},{"label":"2 vCPU","price":150}],"disk":[{"label":"20 GB SSD","price":0},{"label":"40 GB SSD","price":100}]}})
    save_data(db)
    await send_msg(update, context, "admin_menu", f"✅ Провайдер *{name}* добавлен ({price}₽/мес).", reply_markup=kb_admin()); return ADMIN_MENU

async def admin_del_provider(update, context):
    text = update.message.text; db = load_data()
    if text == "◀️ Назад": await update.message.reply_text("Выбери действие.", reply_markup=kb_admin_providers()); return ADMIN_PROVIDERS
    if text.startswith("🗑 ") and text.endswith(" (RU)"):
        name = text[len("🗑 "):-len(" (RU)")]; db["providers"]["ru"]=[p for p in db["providers"]["ru"] if p["name"]!=name]; save_data(db)
        await send_msg(update, context, "admin_menu", f"✅ *{name}* удалён.", reply_markup=kb_admin()); return ADMIN_MENU
    if text.startswith("🗑 ") and text.endswith(" (F)"):
        name = text[len("🗑 "):-len(" (F)")]; db["providers"]["foreign"]=[p for p in db["providers"]["foreign"] if p["name"]!=name]; save_data(db)
        await send_msg(update, context, "admin_menu", f"✅ *{name}* удалён.", reply_markup=kb_admin()); return ADMIN_MENU
    await update.message.reply_text("Выбери из списка."); return ADMIN_DEL_PROVIDER

async def show_param_editor(query, ptype, pid, param):
    db = load_data(); p = find_provider(db,ptype,pid); opts = p["configs"].get(param,[])
    msg = f"✏️ *{p['name']}* — {PARAM_NAMES[param]}\n\nВарианты:\n"
    for i,o in enumerate(opts): msg += f"  {i+1}. {o['label']} — {o['price']}₽\n"
    rows = []
    for i,o in enumerate(opts): rows.append([InlineKeyboardButton(f"✏️ {o['label']}", callback_data=f"eopt_ed_{i}"),InlineKeyboardButton("🗑", callback_data=f"eopt_del_{i}")])
    rows.append([InlineKeyboardButton("➕ Добавить", callback_data="eopt_add")])
    await query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(rows), parse_mode="Markdown")

async def admin_edit_provider(update, context):
    text = update.message.text; ud = context.user_data; db = load_data()
    if text == "◀️ Назад": await update.message.reply_text("Выбери действие.", reply_markup=kb_admin_providers()); return ADMIN_PROVIDERS
    ptype = None
    if text.startswith("🇷🇺 "): ptype="ru"; p=next((x for x in db["providers"]["ru"] if x["name"]==text[len("🇷🇺 "):]),None)
    elif text.startswith("🌍 "): ptype="foreign"; p=next((x for x in db["providers"]["foreign"] if x["name"]==text[len("🌍 "):]),None)
    else: await update.message.reply_text("Выбери."); return ADMIN_EDIT_PROVIDER
    if not p: await update.message.reply_text("Не найден."); return ADMIN_EDIT_PROVIDER
    ud["eptype"]=ptype; ud["epid"]=p["id"]
    await update.message.reply_text(f"✏️ *{p['name']}*", parse_mode="Markdown", reply_markup=kb_back())
    await update.message.reply_text("Параметр:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✏️ ОЗУ",callback_data=f"ep_{ptype}_{p['id']}_ram"),InlineKeyboardButton("✏️ CPU",callback_data=f"ep_{ptype}_{p['id']}_cpu"),InlineKeyboardButton("✏️ Диск",callback_data=f"ep_{ptype}_{p['id']}_disk")]]))
    return ADMIN_EDIT_PARAM

async def admin_edit_param(update, context):
    ud = context.user_data
    if update.message:
        if update.message.text == "◀️ Назад":
            db = load_data(); rows = [[f"🇷🇺 {p['name']}"] for p in db["providers"]["ru"]] + [[f"🌍 {p['name']}"] for p in db["providers"]["foreign"]]
            rows.append(["◀️ Назад"]); await update.message.reply_text("Выбери провайдера:", reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True)); return ADMIN_EDIT_PROVIDER
        return ADMIN_EDIT_PARAM
    q = update.callback_query; await q.answer(); cb = q.data
    ptype = ud.get("eptype"); pid = ud.get("epid")
    if cb.startswith("ep_"):
        parts = cb[3:].split("_")
        if parts[0]=="ru": pt="ru"; rest="_".join(parts[1:])
        else: pt="foreign"; rest="_".join(parts[1:])
        param=rest.split("_")[-1]; p_id="_".join(rest.split("_")[:-1])
        ud["eptype"]=pt; ud["epid"]=p_id; ud["eparam"]=param
        await show_param_editor(q,pt,p_id,param); return ADMIN_EDIT_PARAM
    if cb == "eopt_add":
        await q.edit_message_text("Введи название нового варианта (например: *4 GB*):", parse_mode="Markdown"); return ADMIN_ADD_OPT_LABEL
    if cb.startswith("eopt_del_"):
        idx=int(cb.split("_")[-1]); db=load_data(); p=find_provider(db,ptype,pid); opts=p["configs"][ud["eparam"]]
        if len(opts)<=1: await q.answer("Нельзя удалить последний!", show_alert=True); return ADMIN_EDIT_PARAM
        opts.pop(idx); save_data(db); await show_param_editor(q,ptype,pid,ud["eparam"]); return ADMIN_EDIT_PARAM
    if cb.startswith("eopt_ed_"):
        idx=int(cb.split("_")[-1]); ud["eopt_idx"]=idx; db=load_data(); p=find_provider(db,ptype,pid); o=p["configs"][ud["eparam"]][idx]
        await q.edit_message_text(f"✏️ *{o['label']}* ({o['price']}₽)\n\nВведи новое название:", parse_mode="Markdown"); return ADMIN_EDIT_OPT_LABEL

async def admin_add_opt_label(update, context):
    context.user_data["new_opt_label"] = update.message.text.strip()
    await update.message.reply_text(f"Название: *{context.user_data['new_opt_label']}*\n\nВведи цену (0 = включено):", parse_mode="Markdown"); return ADMIN_ADD_OPT_PRICE

async def admin_add_opt_price(update, context):
    ud = context.user_data
    if update.callback_query: return await admin_edit_param(update, context)
    try: price=int(update.message.text.strip())
    except: await update.message.reply_text("Только число:"); return ADMIN_ADD_OPT_PRICE
    db=load_data(); p=find_provider(db,ud["eptype"],ud["epid"]); p["configs"][ud["eparam"]].append({"label":ud["new_opt_label"],"price":price}); save_data(db)
    await update.message.reply_text(f"✅ Добавлено: *{ud['new_opt_label']}* ({price}₽)", parse_mode="Markdown", reply_markup=kb_back()); return ADMIN_EDIT_PARAM

async def admin_edit_opt_label(update, context):
    context.user_data["new_opt_label"] = update.message.text.strip()
    await update.message.reply_text(f"Новое название: *{context.user_data['new_opt_label']}*\n\nВведи цену:", parse_mode="Markdown"); return ADMIN_EDIT_OPT_PRICE

async def admin_edit_opt_price(update, context):
    ud = context.user_data
    if update.callback_query: return await admin_edit_param(update, context)
    try: price=int(update.message.text.strip())
    except: await update.message.reply_text("Только число:"); return ADMIN_EDIT_OPT_PRICE
    db=load_data(); p=find_provider(db,ud["eptype"],ud["epid"]); p["configs"][ud["eparam"]][ud["eopt_idx"]]={"label":ud["new_opt_label"],"price":price}; save_data(db)
    await update.message.reply_text(f"✅ Обновлено: *{ud['new_opt_label']}* ({price}₽)", parse_mode="Markdown", reply_markup=kb_back()); return ADMIN_EDIT_PARAM

# ── КОМАНДЫ АДМИНА ─────────────────────────────────────────────────────────
async def stats_cmd(update, context):
    if update.effective_user.id != ADMIN_ID: return
    orders = load_orders(); now = datetime.now()
    subs = [o for o in orders if o["status"]=="done" and o.get("config",{}).get("type")=="subscription"]
    vpns = [o for o in orders if o["status"]=="done" and o.get("config",{}).get("type")=="own_vpn"]
    pending = [o for o in orders if o["status"]=="pending"]
    inprog = [o for o in orders if o["status"]=="in_progress"]
    cancelled = [o for o in orders if o["status"]=="cancelled"]
    exp_soon = 0
    for o in subs:
        exp = o.get("expires_date","")
        if exp:
            try:
                if 0 <= (datetime.strptime(exp,"%d.%m.%Y")-now).days <= 7: exp_soon += 1
            except: pass
    revenue = 0
    for o in orders:
        if o["status"] not in ("done","in_progress"): continue
        try:
            if datetime.strptime(o["date"],"%d.%m.%Y %H:%M").month == now.month:
                revenue += o.get("config",{}).get("price",0) if o.get("config",{}).get("type")=="subscription" else get_service_price()
        except: pass
    await update.message.reply_text(f"📊 *Статистика {SERVICE_NAME}*\n\n📋 Подписки: *{len(subs)}* активных\n🖥 Свой VPN: *{len(vpns)}* активных\n\n⏳ Ожидают: *{len(pending)}*\n🔄 В работе: *{len(inprog)}*\n❌ Отменено: *{len(cancelled)}*\n\n⚠️ Истекают в 7 дней: *{exp_soon}*\n💰 Выручка за месяц: *{revenue}₽*\n📦 Всего заказов: *{len(orders)}*", parse_mode="Markdown", reply_markup=kb_admin())

async def find_cmd(update, context):
    if update.effective_user.id != ADMIN_ID: return
    args = context.args
    if not args: await update.message.reply_text("Использование:\n/find 7 — по ID\n/find @username — по нику"); return
    q = args[0].lstrip("@").lower(); orders = load_orders()
    found = [o for o in orders if (q.isdigit() and o["id"]==int(q)) or (not q.isdigit() and (q in o.get("username","").lower() or q in o.get("first_name","").lower()))]
    if not found: await update.message.reply_text("Не найдено."); return
    for o in found[:5]:
        sm = {"pending":"⏳","in_progress":"🔄","done":"✅","cancelled":"❌"}.get(o["status"],"?")
        await update.message.reply_text(order_detail(o)+f"\n\nСтатус: {sm}", parse_mode="Markdown")

async def ref_cmd(update, context):
    user = update.effective_user; code = get_ref_code(user.id)
    refs = load_refs(); rd = refs.get(str(user.id),{})
    bot_user = await context.bot.get_me()
    link = f"https://t.me/{bot_user.username}?start={code}"
    await update.message.reply_text(f"🎁 Твоя реферальная ссылка:\n`{link}`\n\nПриглашено: *{len(rd.get('invited',[]))}* | Бонус: *{rd.get('bonus_gb',0)} ГБ*", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📤 Поделиться", url=f"https://t.me/share/url?url={link}")]]))

# ── ФОНОВЫЕ ЗАДАЧИ ─────────────────────────────────────────────────────────
async def check_expiring(ctx):
    orders = load_orders(); now = datetime.now()
    for o in orders:
        if o.get("status")!="done" or o.get("config",{}).get("type")!="subscription" or o.get("renewal_reminder_sent"): continue
        exp = o.get("expires_date","")
        if not exp: continue
        try:
            dl = (datetime.strptime(exp,"%d.%m.%Y")-now).days
            if 0<=dl<=3:
                price = o.get("config",{}).get("price",0)
                kb = InlineKeyboardMarkup([[InlineKeyboardButton("♻️ Продлить", callback_data=f"ren_{o['id']}")]])
                await ctx.bot.send_message(o["user_id"], f"⏳ Подписка *#{o['id']}* истекает через *{dl} дн.* ({exp})\n\nСтоимость продления: *{price}₽/мес*\n\n{MY_CONTACT}", reply_markup=kb, parse_mode="Markdown")
                o["renewal_reminder_sent"]=True
        except: pass
    save_orders(orders)

async def check_pending(ctx):
    orders = load_orders(); now = datetime.now()
    for o in orders:
        if o.get("status") not in ("pending","in_progress") or o.get("admin_reminded"): continue
        try:
            if (now-datetime.strptime(o["date"],"%d.%m.%Y %H:%M")).total_seconds()/3600 >= 24:
                await ctx.bot.send_message(ADMIN_ID, f"⚠️ Заказ *#{o['id']}* ждёт {int((now-datetime.strptime(o['date'],'%d.%m.%Y %H:%M')).total_seconds()/3600)} ч.!\n{o.get('order_kind','')} — {o.get('first_name') or o.get('username','')}", parse_mode="Markdown")
                o["admin_reminded"]=True
        except: pass
    save_orders(orders)

async def noop(update, context):
    if update.callback_query: await update.callback_query.answer()

# ── ЗАПУСК ─────────────────────────────────────────────────────────────────
def main():
    os.makedirs("images", exist_ok=True)
    app = Application.builder().token(TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            CommandHandler("ref", ref_cmd),
            CallbackQueryHandler(renew_confirm_callback, pattern=r"^renconf_\d+$|^renabort_\d+$"),
            CallbackQueryHandler(upgrade_sub_done_callback, pattern=r"^sg_(upgrade_done|back)$"),
        ],
        states={
            MAIN_MENU:  [MessageHandler(filters.TEXT & ~filters.COMMAND, main_menu)],
            VPN_CHOICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, vpn_choice)],
            MY_SERVICES:[MessageHandler(filters.TEXT & ~filters.COMMAND, my_services)],
            SUB_TYPE:   [MessageHandler(filters.TEXT & ~filters.COMMAND, sub_type)],
            SUB_CONFIG: [MessageHandler(filters.TEXT & ~filters.COMMAND, sub_config), CallbackQueryHandler(sub_config)],
            SUB_GB_INPUT:[MessageHandler(filters.TEXT & ~filters.COMMAND, sub_gb_input)],
            SUB_SUMMARY:[MessageHandler(filters.TEXT & ~filters.COMMAND, sub_summary_handler)],
            SUB_DIGITS: [MessageHandler(filters.TEXT & ~filters.COMMAND, sub_digits)],
            VPN_TYPE:   [MessageHandler(filters.TEXT & ~filters.COMMAND, vpn_type)],
            RU_PROVIDER:[MessageHandler(filters.TEXT & ~filters.COMMAND, ru_provider)],
            RU_CONFIG:  [MessageHandler(filters.TEXT & ~filters.COMMAND, ru_config), CallbackQueryHandler(ru_config)],
            FOREIGN_PROVIDER:[MessageHandler(filters.TEXT & ~filters.COMMAND, foreign_provider)],
            FOREIGN_CONFIG:[MessageHandler(filters.TEXT & ~filters.COMMAND, foreign_config), CallbackQueryHandler(foreign_config)],
            VPS_SUMMARY:[MessageHandler(filters.TEXT & ~filters.COMMAND, vps_summary_handler)],
            RENEW_DIGITS:[MessageHandler(filters.TEXT & ~filters.COMMAND, renew_digits)],
            UPGRADE_DIGITS:[MessageHandler(filters.TEXT & ~filters.COMMAND, upgrade_digits)],
            ADMIN_MENU: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_menu), CallbackQueryHandler(admin_orders_handler)],
            ADMIN_ORDERS:[CallbackQueryHandler(admin_orders_handler)],
            ADMIN_CLOSE_SUB:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_close_sub)],
            ADMIN_CLOSE_VPN:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_close_vpn)],
            ADMIN_PROVIDERS:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_providers)],
            ADMIN_SUB_SETTINGS:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_sub_settings)],
            ADMIN_EDIT_PRICE:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_edit_price)],
            ADMIN_ADD_PTYPE:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_ptype)],
            ADMIN_ADD_PNAME:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_pname)],
            ADMIN_ADD_PPRICE:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_pprice)],
            ADMIN_DEL_PROVIDER:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_del_provider)],
            ADMIN_EDIT_PROVIDER:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_edit_provider)],
            ADMIN_EDIT_PARAM:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_edit_param), CallbackQueryHandler(admin_edit_param)],
            ADMIN_ADD_OPT_LABEL:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_opt_label)],
            ADMIN_ADD_OPT_PRICE:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_opt_price), CallbackQueryHandler(admin_edit_param)],
            ADMIN_EDIT_OPT_LABEL:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_edit_opt_label)],
            ADMIN_EDIT_OPT_PRICE:[MessageHandler(filters.TEXT & ~filters.COMMAND, admin_edit_opt_price), CallbackQueryHandler(admin_edit_param)],
        },
        fallbacks=[
            CommandHandler("start", start),
            MessageHandler(filters.TEXT & ~filters.COMMAND, auto_restart),
        ],
    )

    app.add_handler(conv)
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("find", find_cmd))

    # Внешние callback-хендлеры (вне ConversationHandler)
    app.add_handler(CallbackQueryHandler(onboarding_callback, pattern=r"^ob_"))
    app.add_handler(CallbackQueryHandler(renew_sub_callback, pattern=r"^ren_\d+$"))
    app.add_handler(CallbackQueryHandler(upgrade_sub_callback, pattern=r"^upg_\d+$"))
    app.add_handler(CallbackQueryHandler(upgrade_sub_done_callback, pattern=r"^sg_(gb_plus|gb_minus|gb_unlimited|gb_manual)$"))
    app.add_handler(CallbackQueryHandler(cancel_sub_callback, pattern=r"^csub_"))
    app.add_handler(CallbackQueryHandler(review_callback, pattern=r"^rv_"))
    app.add_handler(CallbackQueryHandler(noop, pattern="^noop$"))

    # Текст вне диалога — для отзывов
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, review_text), group=1)

    # Фоновые задачи
    jq = app.job_queue
    jq.run_repeating(check_expiring, interval=3600, first=30)
    jq.run_repeating(check_pending, interval=3600, first=60)

    print("✅ MasterConfig бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()

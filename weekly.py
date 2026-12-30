#!/usr/bin/env python3
"""Fetch ProtoTrack weekly vendor reset data, translate with plugin data.db, write weekly_vendors.json."""
import json
import os
import re
import sqlite3
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

API_URL = "https://prototrack.gg/api/vendor-reset-public.php?mode=current"
DB_URLS = (
    "https://raw.githubusercontent.com/MuFen-mker/astrbot_plugin_TheDivision2/master/data/data.db",
    "https://github.com/MuFen-mker/astrbot_plugin_TheDivision2/raw/master/data/data.db",
    "https://cdn.jsdelivr.net/gh/MuFen-mker/astrbot_plugin_TheDivision2@master/data/data.db",
)
OUTPUT_FILE = Path(__file__).resolve().parent / "weekly_vendors.json"
ASSET_BASE = "https://fastly.jsdelivr.net/gh/MuFen-mker/astrbot_plugin_TheDivision2_DataAPI@main/assets"
USER_AGENT = "astrbot_plugin_TheDivision2_DataAPI/1.0 (+https://github.com/MuFen-mker/astrbot_plugin_TheDivision2_DataAPI)"
MIN_RELEASED_VENDORS = 10
MIN_TOTAL_OFFERS = 50
WEEK_RESET_UTC_HOUR = 8
BEIJING_TZ = timezone(timedelta(hours=8))
REQUIRED_META_FIELDS = (
    "week",
    "week_start",
    "week_end",
    "week_start_ts",
    "week_end_ts",
    "updated_at",
    "updated_at_beijing",
)
REQUIRED_TRANSLATION_KEYS = (
    "thetower",
    "roybenitez",
    "dtoc",
    "assaultrifledamage",
    "marksmanrifledamage",
    "spearfallcache",
    "px4stormtypet",
)

STAT_COLORS = {"offensive": "#ff4242", "defensive": "#289eff", "skill": "#f6ff42"}
CORE_ACCENTS = {"offensive": "#ff2e2e", "defensive": "#289eff", "skill": "#f18600"}
MOD_ACCENTS = {"offensive": "#770000", "defensive": "#003f73", "utility": "#ab5f00"}
MOD_ICONS = {"offensive": "攻击协定", "defensive": "防御协定", "utility": "性能协定"}
REGION_ZH = {
    "DC": "华盛顿特区",
    "Dark Zone": "暗区",
    "New York": "纽约",
    "Brooklyn": "布鲁克林",
    "Central Park": "中央公园",
    "Special": "特殊商人",
}
BANNER_MAP = {
    "white-house": "白宫",
    "clan": "战队",
    "countdown": "倒计时行动",
    "theater": "戏院",
    "campus": "校区",
    "castle": "城堡",
    "dz-east": "东暗区",
    "dz-west": "西暗区",
    "dz-south": "南暗区",
    "haven": "避风港",
    "bridge": "大桥",
    "cassie": "凯西",
}
ALIASES = {
    "dtoc": "damageoutofcover",
    "assaultrifledamage": "ardamage",
    "marksmanrifledamage": "mmrdamage",
    "perfectnaked": "perfectlynaked",
}
CURRENCY_ZH = {
    "Countdown Requisition": "倒计时征用点",
    "Countdown Requisition Credits": "倒计时征用点",
    "DZ Resources": "暗区资源",
    "Textiles": "纺织品",
    "Credits": "信用点",
    "Escalation Tokens": "恶化代币",
}


def norm_key(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def lookup(maps, value, *keys):
    key = norm_key(value)
    key = ALIASES.get(key, key)
    if not key:
        return None
    for name in keys:
        table = maps.get(name) or {}
        if key in table:
            return table[key]
    return None


def translate_term(maps, value, *keys):
    if not value:
        return ""
    found = lookup(maps, value, *keys)
    return found if found else value


def asset_url(folder, name):
    return f"{ASSET_BASE}/{quote(folder)}/{quote(str(name))}.png"


def fetch_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if getattr(resp, "status", 200) != 200:
            raise RuntimeError(f"HTTP {resp.status} for {url}")
        return json.loads(resp.read().decode("utf-8-sig"))


def fetch_db(timeout=30):
    local_db = os.environ.get("WEEKLY_DB_PATH")
    if local_db:
        local_path = Path(local_db)
        if not local_path.is_file():
            raise RuntimeError(f"WEEKLY_DB_PATH not found: {local_path}")
        return local_path
    payload = None
    errors = []
    for db_url in DB_URLS:
        try:
            req = urllib.request.Request(db_url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if getattr(resp, "status", 200) != 200:
                    raise RuntimeError(f"HTTP {resp.status} for {db_url}")
                data = resp.read()
            if len(data) < 1024:
                raise RuntimeError(f"downloaded data.db is too small from {db_url}")
            payload = data
            break
        except Exception as exc:
            errors.append(f"{db_url}: {exc}")
    if payload is None:
        raise RuntimeError("failed to download data.db: " + " | ".join(errors))
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    try:
        tmp.write(payload)
        tmp.close()
        return Path(tmp.name)
    except Exception:
        tmp.close()
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        raise


def load_maps(db_path):
    maps = {name: {} for name in ("brands", "gear", "weapons", "talents", "translations", "attrs", "mods")}
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        for r in con.execute("SELECT name_en, name_zh FROM equipment_group"):
            if r["name_en"] and r["name_zh"]:
                maps["brands"][norm_key(r["name_en"])] = r["name_zh"]
        for r in con.execute("SELECT name_en, name_zh FROM gear"):
            if r["name_en"] and r["name_zh"]:
                maps["gear"][norm_key(r["name_en"])] = r["name_zh"]
        for r in con.execute("SELECT name_en, name_zh FROM weapon"):
            if r["name_en"] and r["name_zh"]:
                maps["weapons"][norm_key(r["name_en"])] = r["name_zh"]
        for r in con.execute("SELECT name_en, name_zh, \"icon path\" FROM talent"):
            if r["name_en"] and r["name_zh"]:
                maps["talents"][norm_key(r["name_en"])] = (r["name_zh"], r["icon path"] or "")
        for r in con.execute("SELECT name_en, name_zh FROM translations"):
            if r["name_en"] and r["name_zh"]:
                maps["translations"][norm_key(r["name_en"])] = r["name_zh"]
        for table in ("gear_attributes", "weapon_attributes"):
            for r in con.execute(f"SELECT entry_name_en, entry_name_zh FROM {table}"):
                if r["entry_name_en"] and r["entry_name_zh"]:
                    maps["attrs"][norm_key(r["entry_name_en"])] = r["entry_name_zh"]
        for r in con.execute("SELECT attributes_en, attributes_zh FROM mods_attributes"):
            if r["attributes_en"] and r["attributes_zh"]:
                maps["attrs"][norm_key(r["attributes_en"])] = r["attributes_zh"]
        for r in con.execute("SELECT name_en, name_zh, icon FROM mods"):
            if r["name_en"] and r["name_zh"]:
                maps["mods"][norm_key(r["name_en"])] = (r["name_zh"], r["icon"] or "")
    finally:
        con.close()
    return maps


def format_value(value, unit):
    if value is None:
        return ""
    try:
        num = float(value)
        text = str(int(num)) if num.is_integer() else f"{num:g}"
    except (TypeError, ValueError):
        text = str(value)
    if unit == "%":
        return text + "%"
    if unit == "/s":
        return text + "/s"
    if unit in ("charges / count", "count"):
        return "+" + text
    if unit:
        return f"{text} {unit}"
    try:
        num = float(value)
        if num.is_integer() and abs(num) >= 1000:
            return f"{int(num):,}"
    except (TypeError, ValueError):
        pass
    return text


def make_stat(roll, maps, is_core=False):
    is_fixed = roll.get("name") is None and "type" in roll
    name = roll.get("name") or roll.get("type") or ""
    value = roll.get("value") if roll.get("value") is not None else roll.get("num")
    max_value = roll.get("max")
    percent = None
    try:
        if value is not None and max_value is not None and float(max_value) > 0:
            percent = round(max(0.0, min(float(value) / float(max_value) * 100.0, 100.0)), 1)
    except (TypeError, ValueError):
        percent = None
    value_text = format_value(value, roll.get("unit"))
    if is_fixed and value is not None:
        try:
            if float(value) > 0:
                value_text = "+" + value_text
        except (TypeError, ValueError):
            pass
    return {
        "label": translate_term(maps, name, "attrs", "translations"),
        "value_text": value_text,
        "percent": percent,
        "color": STAT_COLORS.get(roll.get("category"), "#fba000"),
        "is_core": bool(is_core),
    }


def make_talent(maps, raw):
    if not raw:
        return None
    key = norm_key(raw)
    key = ALIASES.get(key, key)
    entry = maps["talents"].get(key)
    if entry:
        name_zh, icon = entry
        return {"name": name_zh, "icon": icon.replace(" ", "%20")}
    return {"name": raw, "icon": ""}


def make_badges(offer):
    badges = []
    for key, label in (("isNamed", "具名"), ("gearSet", "装备组"), ("mustBuy", "必买"), ("expertise", "专精"), ("statLibrary", "属性库")):
        if offer.get(key):
            badges.append(label)
    return badges


def make_price(offer, vendor_id):
    price = offer.get("price")
    if price is None:
        return "", ""
    try:
        num = float(price)
        text = f"{int(num):,}" if num.is_integer() else f"{num:,.2f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        text = str(price)
    currency = offer.get("currency")
    if currency:
        currency_zh = CURRENCY_ZH.get(currency, currency)
    elif vendor_id == "countdown":
        currency_zh = "倒计时征用点"
    elif vendor_id == "danny":
        currency_zh = "纺织品"
    elif str(vendor_id).startswith("dz-"):
        currency_zh = "暗区资源"
    else:
        currency_zh = "信用点"
    return text, currency_zh


def mod_family_info(scan_title, maps):
    if not scan_title:
        return "", "", "#fba000", "装备系统改造模块"
    if ":" in scan_title:
        family, suffix = scan_title.split(":", 1)
    else:
        family, suffix = scan_title, ""
    family = family.strip()
    suffix = suffix.strip()
    family_key = family.split()[0].lower() if family else ""
    mod_entry = maps["mods"].get(norm_key(family))
    family_zh = mod_entry[0] if mod_entry else (lookup(maps, family, "translations") or family)
    suffix_zh = translate_term(maps, suffix, "translations", "attrs") if suffix else ""
    accent = MOD_ACCENTS.get(family_key, "#fba000")
    icon_name = MOD_ICONS.get(family_key, "装备系统改造模块")
    return family_zh, suffix_zh, accent, icon_name


def base_card(kind, accent, title, subtitle, offer, vendor_id, icon="", type_label="", type_icon="", stats_line=None, stats=None, talent=None, badges=None):
    price_text, price_currency = make_price(offer, vendor_id)
    return {
        "kind": kind,
        "accent": accent,
        "title": title,
        "subtitle": subtitle,
        "type_label": type_label,
        "icon": icon,
        "type_icon": type_icon,
        "stats_line": stats_line or [],
        "stats": stats or [],
        "talent": talent,
        "badges": badges if badges is not None else [],
        "price_text": price_text,
        "price_currency": price_currency,
    }


def build_gear_card(offer, maps, vendor_id):
    slot_zh = translate_term(maps, offer.get("slot"), "translations")
    brand_en = offer.get("brand") or ""
    brand_zh = lookup(maps, brand_en, "brands", "translations") or brand_en
    if offer.get("isNamed"):
        title = lookup(maps, offer.get("name"), "gear", "translations") or offer.get("name") or ""
        subtitle = brand_zh
    elif offer.get("gearSet"):
        title = brand_zh or offer.get("name") or ""
        subtitle = "装备组"
    else:
        title = brand_zh or offer.get("name") or ""
        subtitle = "品牌组"
    rolls = offer.get("rolls") or []
    stats = [make_stat(r, maps, i == 0) for i, r in enumerate(rolls)]
    stats.extend(make_stat(f, maps) for f in (offer.get("fixedStats") or []))
    core_category = rolls[0].get("category") if rolls else None
    return base_card(
        "gear",
        CORE_ACCENTS.get(core_category, "#289eff"),
        title,
        subtitle,
        offer,
        vendor_id,
        icon=asset_url("Main icons", brand_zh) if brand_zh else "",
        type_label=slot_zh,
        type_icon=asset_url("Main icons", slot_zh) if slot_zh else "",
        stats=stats,
        talent=make_talent(maps, offer.get("talent")),
        badges=make_badges(offer),
    )


def build_weapon_card(offer, maps, vendor_id):
    slot_zh = translate_term(maps, offer.get("slot"), "translations")
    title = lookup(maps, offer.get("name"), "weapons", "translations") or offer.get("name") or ""
    ref = offer.get("weaponReference") or {}
    stats_line = []
    if ref.get("baseDamage") is not None:
        try:
            stats_line.append(f"DMG: {float(ref['baseDamage']):,.0f}")
        except (TypeError, ValueError):
            stats_line.append(f"DMG: {ref['baseDamage']}")
    if ref.get("baseRpm") is not None:
        try:
            stats_line.append(f"RPM: {int(round(float(ref['baseRpm'])))}")
        except (TypeError, ValueError):
            stats_line.append(f"RPM: {ref['baseRpm']}")
    rolls = offer.get("rolls") or []
    stats = [make_stat(r, maps, i == 0) for i, r in enumerate(rolls)]
    stats.extend(make_stat(f, maps) for f in (offer.get("fixedStats") or []))
    return base_card(
        "weapon",
        "#fba000",
        title,
        slot_zh,
        offer,
        vendor_id,
        icon=asset_url("Main icons", slot_zh) if slot_zh else "",
        stats_line=stats_line,
        stats=stats,
        talent=make_talent(maps, offer.get("talent")),
        badges=make_badges(offer),
    )


def build_mod_card(offer, maps, vendor_id):
    rolls = offer.get("rolls") or []
    stats = [make_stat(r, maps) for r in rolls]
    if offer.get("type") == "gear-mod":
        family_zh, suffix_zh, accent, icon_name = mod_family_info(offer.get("scanTitle") or "", maps)
        if not rolls:
            title = "装备模组 · 无属性"
        elif suffix_zh:
            title = f"{family_zh}：{suffix_zh}"
        else:
            title = family_zh or offer.get("name") or ""
        return base_card(
            "gear-mod",
            accent,
            title,
            "护甲模组",
            offer,
            vendor_id,
            icon=asset_url("Main icons", icon_name),
            stats=stats,
            badges=make_badges(offer),
        )
    skill = offer.get("skill") or ""
    skill_zh = translate_term(maps, skill, "translations") or skill
    labels = [stat["label"] for stat in stats if stat.get("label")]
    if skill_zh and labels:
        title = f"{skill_zh} · {' / '.join(labels)}"
    else:
        title = offer.get("name") or ""
    return base_card(
        "skill-mod",
        "#fba000",
        title,
        "技能配件",
        offer,
        vendor_id,
        icon=asset_url("Main icons", skill_zh) if skill_zh else "",
        stats=stats,
        badges=make_badges(offer),
    )


def build_supply_card(offer, maps, vendor_id):
    name = offer.get("name") or ""
    title = lookup(maps, name, "translations") or name
    slot_zh = translate_term(maps, offer.get("slot"), "translations")
    if offer.get("slot") == "Schematic":
        icon = asset_url("other", "天赋示意图" if "Talent" in name else "词条示意图")
    else:
        icon = asset_url("other", "原型缓存箱")
    return base_card(
        "supply",
        "#6b7280",
        title,
        slot_zh,
        offer,
        vendor_id,
        icon=icon,
        badges=make_badges(offer),
    )


def build_generic_card(offer, maps, vendor_id):
    title = lookup(maps, offer.get("name"), "translations") or offer.get("name") or ""
    slot_zh = translate_term(maps, offer.get("slot"), "translations")
    return base_card("supply", "#6b7280", title, slot_zh, offer, vendor_id, badges=make_badges(offer))


def build_vendor(vendor, maps):
    vendor_id = vendor.get("id") or ""
    offers = [dict(offer, _vendor_id=vendor_id) for offer in (vendor.get("offers") or [])]
    buckets = {"gear": [], "weapon": [], "mod": [], "supply": []}
    for offer in offers:
        offer_type = offer.get("type")
        if offer_type == "gear":
            buckets["gear"].append(build_gear_card(offer, maps, vendor_id))
        elif offer_type == "weapon":
            buckets["weapon"].append(build_weapon_card(offer, maps, vendor_id))
        elif offer_type in ("gear-mod", "skill-mod"):
            buckets["mod"].append(build_mod_card(offer, maps, vendor_id))
        elif offer_type == "supply":
            buckets["supply"].append(build_supply_card(offer, maps, vendor_id))
        else:
            buckets["supply"].append(build_generic_card(offer, maps, vendor_id))
    section_titles = {"gear": "护甲", "weapon": "武器", "mod": "配件", "supply": "补给与示意图"}
    sections = [
        {"key": key, "title": section_titles[key], "cards": buckets[key]}
        for key in ("gear", "weapon", "mod", "supply")
        if buckets[key]
    ]
    name_en = vendor.get("name") or ""
    name_zh = lookup(maps, name_en, "translations") or name_en
    return {
        "id": vendor_id,
        "name": name_zh,
        "name_en": name_en,
        "region": REGION_ZH.get(vendor.get("region"), vendor.get("region") or ""),
        "banner": BANNER_MAP.get(vendor_id),
        "sections": sections,
    }


def parse_published_utc(value):
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def week_window(week):
    day = datetime.strptime(str(week), "%Y-%m-%d").replace(tzinfo=timezone.utc)
    start = day.replace(hour=WEEK_RESET_UTC_HOUR, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=7)


def format_beijing(dt, with_seconds=False):
    if dt is None:
        return ""
    fmt = "%Y-%m-%d %H:%M:%S" if with_seconds else "%Y-%m-%d %H:%M"
    return dt.astimezone(BEIJING_TZ).strftime(fmt)


def read_existing_meta():
    if not OUTPUT_FILE.is_file():
        return {}
    try:
        payload = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    meta = payload.get("meta") if isinstance(payload, dict) else None
    return meta if isinstance(meta, dict) else {}


def has_complete_meta(meta):
    return isinstance(meta, dict) and all(key in meta for key in REQUIRED_META_FIELDS) and meta.get("week_end_ts") is not None


def existing_expiry_ts(meta):
    try:
        value = meta.get("week_end_ts")
        if value is not None:
            return float(value)
    except (TypeError, ValueError):
        pass
    try:
        week = meta.get("week")
        if week:
            _, end = week_window(week)
            return end.timestamp()
    except Exception:
        pass
    return None


def force_refresh_enabled():
    return str(os.environ.get("FORCE_REFRESH", "")).strip().lower() in ("1", "true", "yes", "on")


def main():
    force_refresh = force_refresh_enabled()
    now = datetime.now(timezone.utc)
    existing_meta = read_existing_meta()
    existing_complete = has_complete_meta(existing_meta)
    existing_week = str(existing_meta.get("week") or "")
    existing_expiry = existing_expiry_ts(existing_meta)

    if not force_refresh and existing_complete and existing_expiry is not None and now.timestamp() < existing_expiry:
        print(f"当前周数据未过期：week={existing_week}，过期时间={existing_meta.get('week_end')}（北京时间），跳过抓取")
        return 0

    api = fetch_json(API_URL)
    if not api.get("success"):
        raise RuntimeError(f"ProtoTrack API returned failure: {api.get('error')}")
    if not api.get("api_version"):
        raise RuntimeError("ProtoTrack API response missing api_version")
    data = api.get("data") or {}
    week = data.get("week")
    if not week:
        raise RuntimeError("ProtoTrack API response missing data.week")
    try:
        start_dt, end_dt = week_window(week)
    except ValueError as exc:
        raise RuntimeError(f"invalid data.week: {week!r}") from exc

    if existing_complete and not force_refresh and existing_week and week <= existing_week:
        print(f"数据尚未刷新：现有 {existing_week}，API 仍返回 {week}，等待下次重试")
        return 0

    released = [v for v in (data.get("vendors") or []) if v.get("status") == "released" and v.get("offers")]
    total_offers = sum(len(v.get("offers") or []) for v in released)
    if len(released) < MIN_RELEASED_VENDORS or total_offers < MIN_TOTAL_OFFERS:
        print(f"跳过更新：数据未完整 released_vendors={len(released)} offers={total_offers}")
        return 0
    db_path = fetch_db()
    owns_db = not os.environ.get("WEEKLY_DB_PATH")
    try:
        maps = load_maps(db_path)
    finally:
        if owns_db:
            try:
                os.unlink(db_path)
            except OSError:
                pass
    missing_translations = [key for key in REQUIRED_TRANSLATION_KEYS if key not in maps["translations"]]
    if missing_translations:
        raise RuntimeError(f"data.db translations missing required keys: {missing_translations}")
    vendors = [build_vendor(v, maps) for v in released]
    published_values = [v.get("published_at") for v in (data.get("vendors") or []) if v.get("published_at")]
    published_raw = max(published_values) if published_values else ""
    published_dt = parse_published_utc(published_raw)
    meta = {
        "week": week,
        "week_start": format_beijing(start_dt),
        "week_end": format_beijing(end_dt),
        "week_start_ts": int(start_dt.timestamp()),
        "week_end_ts": int(end_dt.timestamp()),
        "updated_at": published_raw,
        "updated_at_beijing": format_beijing(published_dt, with_seconds=True) if published_dt else "",
        "source": "ProtoTrack.gg",
        "data_revision": api.get("data_revision") or "",
    }
    output = {"meta": meta, "vendors": vendors}
    OUTPUT_FILE.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts = {}
    for vendor in vendors:
        for section in vendor["sections"]:
            counts[section["key"]] = counts.get(section["key"], 0) + len(section["cards"])
    print(
        f"wrote {OUTPUT_FILE} week={week} 北京时间={meta['week_start']}~{meta['week_end']} "
        f"updated_at_beijing={meta['updated_at_beijing']} vendors={len(vendors)} offers={sum(counts.values())} sections={counts}"
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"weekly vendor update failed: {exc}", file=sys.stderr)
        sys.exit(1)

import json
import os
import random
import re
import time
import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

CONFIG_FILE = "config.json"

PRESET_CITIES = {
    "washingtondc": "Washington D.C.",
    "newyork": "New York",
    "atlanta": "Atlanta",
    "chicago": "Chicago",
    "dallas": "Dallas",
    "denver": "Denver",
    "losangeles": "Los Angeles",
    "sandiego": "San Diego",
    "sfbay": "San Francisco",
    "sacramento": "Sacramento",
    "miami": "Miami",
    "houston": "Houston",
    "seattle": "Seattle",
}

DEFAULT_CONFIG = {
    "selected_cities": ["washingtondc", "newyork", "atlanta"],
    "custom_subdomains": "",
    "query": "tile",
    "section": "bbb",
    "max_ads": 100,
    "only_with_phone": False,
    "title_keywords": "tile, tiler, tiling, backsplash, grout, regrout, porcelain, ceramic, marble, mosaic",
    "title_stop_words": (
        "handyman, paint, painter, painting, drywall, sheetrock, electric, electrician, "
        "plumb, plumber, plumbing, roof, roofing, hvac, deck, fence, carpenter, carpentry, "
        "landscap, lawn, tree, moving, junk, hauling, carpet, hardwood, wallpaper, tv mount, "
        "power wash, pressure wash"
    ),
    "global_stop_words": (
        "we are hiring, now hiring, help wanted, looking for a job, showroom, wholesale, "
        "liquidation, for sale, warehouse, reglaze, reglazing, bathtub refinish, tub refinish, "
        "resurfacing"
    ),
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

PHONE_REGEX = re.compile(
    r"(?:\+?1[\s\-\.]?)?\(?\b([2-9]\d{2})\)?[\s\-\.\u00A0]*(\d{3})[\s\-\.\u00A0]*(\d{4})\b"
)

PRICE_REGEX = re.compile(
    r"\$\s?\d{1,5}(?:,\d{3})*(?:\.\d{1,2})?"
    r"(?:\s*(?:-|to)\s*\$?\s?\d{1,5}(?:,\d{3})*(?:\.\d{1,2})?)?"
    r"(?:\s*(?:/|per\s+)?(?:sq\.?\s*ft\.?|sqft|sf|hr|hour|day|job|project))?",
    re.IGNORECASE,
)


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return {**DEFAULT_CONFIG, **data}
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()


def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def clean_text(text):
    if not text:
        return ""
    # Убираем эмодзи и декоративные Unicode-шрифты, оставляем нормальный текст
    cleaned = re.sub(r"[^\x20-\x7E\u0400-\u04FF]", " ", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def extract_phone(text):
    if not text:
        return ""
    match = PHONE_REGEX.search(text)
    if match:
        return f"({match.group(1)}) {match.group(2)}-{match.group(3)}"
    return ""


def extract_prices(text):
    if not text:
        return ""
    matches = [m.group(0).strip() for m in PRICE_REGEX.finditer(text)]
    unique = list(dict.fromkeys(matches))
    return ", ".join(unique[:3])


def parse_list(csv_str):
    return [x.strip().lower() for x in csv_str.split(",") if x.strip()]


def fetch_with_retry(session, url, retries=2):
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, headers=HEADERS, timeout=15)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (403, 429):
                time.sleep(2.5 * (attempt + 1))
        except Exception:
            time.sleep(1.5)
    return None


# --- ИНТЕРФЕЙС ---
st.set_page_config(page_title="Tile Parser — Craigslist", page_icon="🧱", layout="wide")
st.title("🧱 Парсер плиточников (Craigslist)")

cfg = load_config()

with st.sidebar:
    st.header("Настройки поиска")

    selected_cities = st.multiselect(
        "Города",
        options=list(PRESET_CITIES.keys()),
        default=[c for c in cfg["selected_cities"] if c in PRESET_CITIES],
        format_func=lambda x: PRESET_CITIES[x],
    )

    custom_subdomains = st.text_input(
        "Доп. поддомены (через запятую)",
        value=cfg["custom_subdomains"],
        placeholder="например: austin, phoenix, boston",
    )

    query = st.text_input("Поисковый запрос", value=cfg["query"])
    section = st.selectbox(
        "Раздел Craigslist",
        options=["bbb", "sks"],
        index=0 if cfg["section"] == "bbb" else 1,
        format_func=lambda x: "Все услуги (bbb)" if x == "bbb" else "Только Skilled Trade (sks)",
    )
    max_ads = st.slider("Макс. объявлений на город", 20, 200, int(cfg["max_ads"]), step=10)
    only_with_phone = st.checkbox("Оставлять только с телефоном", value=bool(cfg["only_with_phone"]))

    with st.expander("Фильтры и стоп-слова"):
        title_kw_str = st.text_area("Обязательно в заголовке", value=cfg["title_keywords"], height=80)
        title_stop_str = st.text_area("Стоп-слова в заголовке (другие профессии)", value=cfg["title_stop_words"], height=120)
        global_stop_str = st.text_area("Глобальные стоп-слова (везде)", value=cfg["global_stop_words"], height=100)

    if st.button("💾 Сохранить настройки", use_container_width=True):
        save_config({
            "selected_cities": selected_cities,
            "custom_subdomains": custom_subdomains,
            "query": query,
            "section": section,
            "max_ads": max_ads,
            "only_with_phone": only_with_phone,
            "title_keywords": title_kw_str,
            "title_stop_words": title_stop_str,
            "global_stop_words": global_stop_str,
        })
        st.success("Настройки сохранены в config.json")

# Собираем итоговый список городов
cities_to_run = {sub: PRESET_CITIES[sub] for sub in selected_cities}
for raw_sub in parse_list(custom_subdomains):
    if raw_sub not in cities_to_run:
        cities_to_run[raw_sub] = raw_sub.title()

run_btn = st.button("🚀 Запустить парсер", type="primary")

if run_btn:
    if not cities_to_run:
        st.warning("Выбери хотя бы один город в меню слева.")
    else:
        title_kws = parse_list(title_kw_str)
        title_stops = parse_list(title_stop_str)
        global_stops = parse_list(global_stop_str)

        session = requests.Session()
        all_rows = []
        progress = st.progress(0)
        status_box = st.empty()

        total_cities = len(cities_to_run)
        for c_idx, (sub, city_name) in enumerate(cities_to_run.items(), start=1):
            url = f"https://{sub}.craigslist.org/search/{section}?query={query}"
            status_box.info(f"[{c_idx}/{total_cities}] Загружаю список: {city_name}...")
            resp = fetch_with_retry(session, url)

            if not resp:
                st.warning(f"Не удалось загрузить {city_name} (возможно, временное ограничение Craigslist).")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            items = soup.select("li.cl-static-search-result")[:max_ads]

            # Сначала быстро отфильтруем по заголовку
            candidates = []
            for item in items:
                a_tag = item.find("a", href=True)
                if not a_tag:
                    continue
                title_el = item.select_one("div.title")
                loc_el = item.select_one("div.location")
                title = clean_text(title_el.get_text(strip=True) if title_el else "")
                location = clean_text(loc_el.get_text(strip=True) if loc_el else "")
                t_low = title.lower()

                if title_kws and not any(kw in t_low for kw in title_kws):
                    continue
                if any(sw in t_low for sw in title_stops):
                    continue
                if any(sw in t_low for sw in global_stops):
                    continue
                candidates.append((a_tag["href"], title, location))

            for idx, (link, title, location) in enumerate(candidates, start=1):
                status_box.info(f"[{city_name}] Проверяю объявление {idx}/{len(candidates)}: {title[:50]}...")
                ad_resp = fetch_with_retry(session, link)
                body_text = ""
                post_date = ""

                if ad_resp:
                    ad_soup = BeautifulSoup(ad_resp.text, "html.parser")
                    body_el = ad_soup.select_one("#postingbody")
                    if body_el:
                        for qr in body_el.select(".print-information"):
                            qr.decompose()
                        body_text = clean_text(body_el.get_text(" ", strip=True))
                    time_el = ad_soup.select_one("time.date.timeago")
                    if time_el and time_el.has_attr("datetime"):
                        post_date = time_el["datetime"][:10]

                full_text = f"{title} {body_text}"
                if any(sw in full_text.lower() for sw in global_stops):
                    time.sleep(random.uniform(0.4, 0.8))
                    continue

                phone = extract_phone(full_text)
                if only_with_phone and not phone:
                    time.sleep(random.uniform(0.4, 0.8))
                    continue

                prices = extract_prices(full_text)
                all_rows.append({
                    "Мегаполис": city_name,
                    "Телефон": phone,
                    "Заголовок": title,
                    "Район": location,
                    "Цена в тексте": prices,
                    "Ссылка": link,
                    "Дата": post_date,
                    "Описание": body_text[:220],
                    "Статус": "Новый",
                    "Комментарий": "",
                })
                time.sleep(random.uniform(0.6, 1.1))

            progress.progress(c_idx / total_cities)

        status_box.empty()

        if not all_rows:
            st.warning("По текущим фильтрам ничего не найдено.")
        else:
            df = pd.DataFrame(all_rows).drop_duplicates(subset=["Ссылка"])
            with_phone = df[df["Телефон"] != ""].drop_duplicates(subset=["Телефон"])
            without_phone = df[df["Телефон"] == ""]
            df = pd.concat([with_phone, without_phone], ignore_index=True)

            df["_has_phone"] = df["Телефон"].apply(lambda x: 0 if x else 1)
            df = df.sort_values(by=["_has_phone", "Мегаполис", "Дата"], ascending=[True, True, False])
            df = df.drop(columns=["_has_phone"]).reset_index(drop=True)

            st.session_state["results_df"] = df

# --- ПОКАЗ РЕЗУЛЬТАТОВ ---
if "results_df" in st.session_state:
    df = st.session_state["results_df"]
    st.divider()

    col1, col2, col3 = st.columns(3)
    col1.metric("Всего найдено", len(df))
    col2.metric("С телефоном", int((df["Телефон"] != "").sum()))
    col3.metric("Указана цена", int((df["Цена в тексте"] != "").sum()))

    csv_bytes = df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        label="📥 Скачать готовый CSV",
        data=csv_bytes,
        file_name="craigslist_tilers_clean.csv",
        mime="text/csv",
    )

    city_tabs = ["Все города"] + sorted(df["Мегаполис"].unique().tolist())
    selected_tab = st.radio("Фильтр по городу", city_tabs, horizontal=True)
    view_df = df if selected_tab == "Все города" else df[df["Мегаполис"] == selected_tab]

    st.dataframe(
        view_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Ссылка": st.column_config.LinkColumn("Ссылка", display_text="Открыть"),
        },
    )
import re
import shutil
import sqlite3
import time
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By

st.set_page_config(page_title="Car Data Collection", page_icon="🚗", layout="wide")

# ----------------------------------------------------------------------------
# CONFIGURATION
# ----------------------------------------------------------------------------
BASE_DIR = Path(__file__).parent
DB_PATH = str(BASE_DIR / "Cars.db")

# Tables SQL créées dans le notebook (données collectées avec Selenium)
TABLES = {
    "Dakar-Auto": "Dakar_auto_table",
    "Gaaraas": "Gaaraas_table",
}

# Données brutes exportées avec Web Scraper (dossier data/ du dépôt)
RAW_FILES = {
    "Dakar-Auto": BASE_DIR / "data" / "dakar_auto.csv",
    "Gaaraas": BASE_DIR / "data" / "gaaraas.csv",
}

KOBO_URL = "https://ee.kobotoolbox.org/x/k3R9aM11"
GOOGLE_FORM_URL = (
    "https://docs.google.com/forms/d/e/"
    "1FAIpQLSfpbmaG4MDc1c1bTM1LIcj0WGRqs3a7RXiSSbOEnrSIMLqpwQ/viewform"
)

DAKAR_URL = "https://dakar-auto.com/senegal/voitures-4?&page={}"
GAARAAS_URL = "https://www.gaaraas.com/fr/users/dakar-auto?page={}"

# Nombre maximum de pages par site
MAX_PAGES = {"Dakar-Auto": 2780, "Gaaraas": 100}
SECONDS_PER_PAGE = 3  # estimation, pour informer l'utilisateur


# ----------------------------------------------------------------------------
# SELENIUM
# ----------------------------------------------------------------------------
def get_driver():
    """Chrome headless, compatible Streamlit Cloud (packages.txt : chromium)."""
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    chromium = shutil.which("chromium") or shutil.which("chromium-browser")
    chromedriver = shutil.which("chromedriver")
    if chromium:
        options.binary_location = chromium
    service = Service(chromedriver) if chromedriver else Service()
    return webdriver.Chrome(service=service, options=options)


def safe(fn):
    """Renvoie None si l'élément est introuvable (annonce incomplète)."""
    try:
        return fn()
    except Exception:
        return None


def find_containers(driver, selector):
    """Cherche les annonces ; réessaie une fois si la page est encore vide."""
    containers = driver.find_elements(By.CSS_SELECTOR, selector)
    if not containers:
        time.sleep(2)
        containers = driver.find_elements(By.CSS_SELECTOR, selector)
    return containers


def scrape_dakar_auto(first, last, progress=None):
    driver = get_driver()
    data = []
    total = last - first + 1
    try:
        for i, page in enumerate(range(first, last + 1)):
            driver.get(DAKAR_URL.format(page))
            time.sleep(2)
            containers = find_containers(driver, "[class = 'listing-card']")
            if not containers:  # plus de pages
                break
            for container in containers:
                brand = model = year = condition = price = mileage = None
                transmission = fuel = owner = image_url = category = None
                try:
                    title = container.find_element(By.TAG_NAME, "h2").text.split()
                    brand = title[0]
                    model = " ".join(title[1:-1])
                    year = title[-1]
                    condition = container.find_element(By.TAG_NAME, "h4").text.split()[-1]
                    price = "".join(container.find_element(By.TAG_NAME, "h3").text.split()[:-2])
                    attributes = container.find_element(
                        By.CSS_SELECTOR, "[class = 'listing-card__attribute-list list-inline mb-0']"
                    ).text.split()
                    mileage = attributes[2] if "km" in attributes else None
                    transmission = attributes[-2]
                    fuel = attributes[-1]
                    owner = " ".join(
                        container.find_element(By.CSS_SELECTOR, "[class = 'time-author m-0']").text.split()[1:]
                    )
                    image_url = container.find_element(By.CSS_SELECTOR, "[class = 'img-fluid']").get_attribute("src")
                    category = " ".join(container.find_element(By.TAG_NAME, "h4").text.split()[0:-1])
                except Exception:
                    pass
                data.append({
                    "brand": brand, "model": model, "year": year, "condition": condition,
                    "price": price, "mileage": mileage, "transmission": transmission,
                    "fuel": fuel, "owner": owner, "image_url": image_url, "category": category,
                })
            if progress:
                progress((i + 1) / total, f"Page {page} ({i + 1}/{total}) : {len(data)} listings so far")
    finally:
        driver.quit()
    return pd.DataFrame(data)


def scrape_gaaraas(first, last, progress=None):
    driver = get_driver()
    data = []
    total = last - first + 1
    try:
        for i, page in enumerate(range(first, last + 1)):
            driver.get(GAARAAS_URL.format(page))
            time.sleep(2)
            containers = find_containers(driver, "[class = 'common-ad-card ']")
            if not containers:  # plus de pages
                break
            for container in containers:
                title = safe(lambda: container.find_element(
                    By.CSS_SELECTOR, "[class = 'specification-section']").text) or ""
                # le titre est "2012 Peugeot 308" mais l'année peut parfois être ailleurs
                m = re.search(r"\b(19|20)\d{2}\b", title)
                year = m.group() if m else None
                rest = (title.replace(year, "", 1) if year else title).split()
                brand = rest[0] if rest else None
                model = " ".join(rest[1:]) if len(rest) > 1 else None

                price = safe(lambda: container.find_element(By.CLASS_NAME, "price").text.strip()
                             .replace(" ", "").replace("FCFA", "").replace(" ", ""))
                mileage = safe(lambda: "".join(container.find_element(
                    By.CSS_SELECTOR, ".ad-vehicle-mileage .value").text.split()[:-1]))
                gearbox = safe(lambda: container.find_element(By.CSS_SELECTOR, "[class = 'transmission']").text)
                region = safe(lambda: container.find_element(By.CSS_SELECTOR, "[class = 'location']").text)

                data.append({
                    "brand": brand, "model": model, "year": year, "price": price,
                    "mileage": mileage, "gearbox": gearbox, "region": region,
                })
            if progress:
                progress((i + 1) / total, f"Page {page} ({i + 1}/{total}) : {len(data)} listings so far")
    finally:
        driver.quit()
    return pd.DataFrame(data)


# ----------------------------------------------------------------------------
# NETTOYAGE (mêmes règles que dans le notebook)
# ----------------------------------------------------------------------------
def to_num(series):
    """Convertit en nombre ; retente en gardant uniquement les chiffres si besoin."""
    num = pd.to_numeric(series, errors="coerce")
    retry = num.isna() & series.notna()
    if retry.any():
        digits = series[retry].astype(str).str.replace(r"\D", "", regex=True)
        num[retry] = pd.to_numeric(digits, errors="coerce")
    return num


def clean_dakar(df):
    df = df.copy()
    for col in ["year", "price", "mileage"]:
        df[col] = to_num(df[col])
    df = df.dropna(subset=["year"])
    # valeurs manquantes remplacées par la moyenne (comme dans le notebook)
    df["mileage"] = df["mileage"].fillna(df["mileage"].mean())
    df["price"] = df["price"].fillna(df["price"].mean())
    df = df.drop_duplicates().dropna(subset=["price"])
    df["year"] = df["year"].astype(int)
    return df


def clean_gaaraas(df):
    df = df.copy()
    for col in ["year", "price", "mileage"]:
        df[col] = to_num(df[col])
    if df["year"].notna().any():
        df["year"] = df["year"].fillna(int(df["year"].mean()))
    df = df.dropna(subset=["year"]).drop_duplicates()
    df["year"] = df["year"].astype(int)
    return df


# ----------------------------------------------------------------------------
# BASE DE DONNÉES SQL
# ----------------------------------------------------------------------------
def save_to_db(df, table):
    conn = sqlite3.connect(DB_PATH)
    try:
        df.to_sql(table, conn, if_exists="append", index=False)
    finally:
        conn.close()
    st.cache_data.clear()


@st.cache_data(show_spinner=False)
def load_clean(source):
    """Lit la table Selenium dans Cars.db puis applique le nettoyage."""
    if not Path(DB_PATH).exists():
        return None
    conn = sqlite3.connect(DB_PATH)
    try:
        raw = pd.read_sql_query(f"SELECT * FROM {TABLES[source]}", conn)
    except Exception:
        return None
    finally:
        conn.close()
    if raw.empty:
        return None
    return clean_dakar(raw) if source == "Dakar-Auto" else clean_gaaraas(raw)


@st.cache_data(show_spinner=False)
def raw_preview(path):
    """Aperçu + dimensions d'un export Web Scraper (CSV avec BOM)."""
    df = pd.read_csv(path, encoding="utf-8-sig")
    return df.head(50), len(df), len(df.columns)


@st.cache_data(show_spinner=False)
def raw_bytes(path):
    return Path(path).read_bytes()


# ----------------------------------------------------------------------------
# PAGE 1 : SCRAPING
# ----------------------------------------------------------------------------
def page_scrape():
    st.header("Scrape data across multiple pages")
    st.caption("Live scraping with Selenium (headless Chrome). Choose the source and how many pages to scrape.")

    source = st.selectbox("Source", list(MAX_PAGES))
    max_p = MAX_PAGES[source]
    c1, c2 = st.columns(2)
    start_page = int(c1.number_input("First page", min_value=1, max_value=max_p, value=1, step=1))
    n_pages = int(c2.number_input(f"Number of pages to scrape (max {max_p})",
                                  min_value=1, max_value=max_p, value=3, step=1))
    last_page = min(start_page + n_pages - 1, max_p)
    n_real = last_page - start_page + 1
    st.write(f"Pages **{start_page} to {last_page}** ({n_real} pages, about {n_real * 20} listings, "
             f"roughly {n_real * SECONDS_PER_PAGE} seconds).")
    if n_real > 30:
        st.warning("This is a long scraping run. Keep the browser tab open until it finishes.")
    save = st.checkbox("Save the scraped data into the SQL database (Cars.db)", value=False)

    if st.button("Start scraping", type="primary"):
        bar = st.progress(0.0, text="Starting...")
        try:
            func = scrape_dakar_auto if source == "Dakar-Auto" else scrape_gaaraas
            raw = func(start_page, last_page, progress=lambda p, t: bar.progress(min(p, 1.0), text=t))
        except Exception as e:
            bar.empty()
            st.error(f"Scraping failed: {e}")
            return
        bar.empty()
        if raw.empty:
            st.warning("No data found. The site may have changed, blocked the request, or the pages are empty.")
            return

        df = clean_dakar(raw) if source == "Dakar-Auto" else clean_gaaraas(raw)
        st.success(f"{len(raw)} listings scraped, {len(df)} kept after cleaning.")
        st.dataframe(df, width="stretch")
        st.download_button(
            "Download cleaned data (CSV)",
            df.to_csv(index=False).encode("utf-8"),
            file_name=f"{source.lower().replace('-', '_')}_pages_{start_page}_{last_page}.csv",
            mime="text/csv",
        )
        if save:
            save_to_db(raw, TABLES[source])
            st.info(f"Raw scraped rows added to the table {TABLES[source]} of Cars.db.")


# ----------------------------------------------------------------------------
# PAGE 2 : DONNÉES BRUTES (Web Scraper)
# ----------------------------------------------------------------------------
def page_raw():
    st.header("Download raw data (Web Scraper)")
    st.caption("Raw, uncleaned data collected with the Web Scraper Chrome extension.")

    for source, path in RAW_FILES.items():
        st.subheader(source)
        if not path.exists():
            st.warning(f"File not found: data/{path.name}. Add it to the data/ folder of the repository.")
            continue
        preview, n_rows, n_cols = raw_preview(str(path))
        st.write(f"{n_rows:,} rows, {n_cols} columns (first 50 rows shown)")
        st.dataframe(preview, width="stretch")
        st.download_button(
            f"Download {source} raw data (CSV)",
            raw_bytes(str(path)),
            file_name=path.name,
            mime="text/csv",
            key=f"dl_{source}",
        )


# ----------------------------------------------------------------------------
# PAGE 3 : DASHBOARD (données nettoyées, collectées avec Selenium)
# ----------------------------------------------------------------------------
def page_dashboard():
    st.header("Dashboard (cleaned data collected with Selenium)")
    source = st.radio("Source", ["Dakar-Auto", "Gaaraas"], horizontal=True)

    df = load_clean(source)
    if df is None or df.empty:
        st.warning(f"No data found in the table {TABLES[source]} of Cars.db.")
        return
    df = df.dropna(subset=["price"])

    c1, c2, c3 = st.columns(3)
    brands = c1.multiselect("Brand", sorted(df["brand"].dropna().unique()))
    ymin, ymax = int(df["year"].min()), int(df["year"].max())
    year_range = c2.slider("Year", ymin, ymax, (ymin, ymax)) if ymin < ymax else (ymin, ymax)
    hide_outliers = c3.checkbox("Hide extreme prices (top 1%)", value=True)

    if brands:
        df = df[df["brand"].isin(brands)]
    df = df[df["year"].between(*year_range)]
    if source == "Dakar-Auto":
        conditions = st.multiselect("Condition", sorted(df["condition"].dropna().unique()))
        if conditions:
            df = df[df["condition"].isin(conditions)]
    if hide_outliers and len(df) > 10:
        df = df[df["price"] <= df["price"].quantile(0.99)]

    if df.empty:
        st.info("No listing matches these filters.")
        return

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Listings", f"{len(df):,}")
    k2.metric("Average price (F CFA)", f"{df['price'].mean():,.0f}")
    k3.metric("Median price (F CFA)", f"{df['price'].median():,.0f}")
    k4.metric("Median mileage (km)", f"{df['mileage'].median():,.0f}" if df["mileage"].notna().any() else "n/a")

    left, right = st.columns(2)
    top = df["brand"].value_counts().head(10).reset_index()
    top.columns = ["brand", "count"]
    left.plotly_chart(px.bar(top, x="brand", y="count", title="Top 10 brands"), width="stretch")
    right.plotly_chart(px.histogram(df, x="price", nbins=40, title="Price distribution"), width="stretch")

    left, right = st.columns(2)
    by_year = df.groupby("year", as_index=False)["price"].mean()
    left.plotly_chart(px.line(by_year, x="year", y="price", markers=True, title="Average price by year"),
                      width="stretch")
    if df["mileage"].notna().any():
        right.plotly_chart(px.scatter(df, x="mileage", y="price", opacity=0.5, title="Price vs mileage"),
                           width="stretch")

    if source == "Dakar-Auto":
        left, right = st.columns(2)
        left.plotly_chart(px.pie(df, names="fuel", title="Fuel type"), width="stretch")
        right.plotly_chart(px.pie(df, names="transmission", title="Transmission"), width="stretch")
        cat = df["category"].value_counts().reset_index()
        cat.columns = ["category", "count"]
        st.plotly_chart(px.bar(cat, x="category", y="count", title="Vehicle category"), width="stretch")
    else:
        left, right = st.columns(2)
        left.plotly_chart(px.pie(df, names="gearbox", title="Gearbox type"), width="stretch")
        reg = df["region"].value_counts().head(15).reset_index()
        reg.columns = ["region", "count"]
        right.plotly_chart(px.bar(reg, x="region", y="count", title="Region of sale"), width="stretch")

    with st.expander("Show the data"):
        st.dataframe(df, width="stretch")


# ----------------------------------------------------------------------------
# PAGE 4 : FORMULAIRES D'ÉVALUATION
# ----------------------------------------------------------------------------
def page_forms():
    st.header("Evaluation forms")
    st.write("Please take 5 to 10 minutes to evaluate the application. Two versions are available:")
    c1, c2 = st.columns(2)
    c1.link_button("Open the Kobo form", KOBO_URL, width="stretch")
    c2.link_button("Open the Google Form", GOOGLE_FORM_URL, width="stretch")


# ----------------------------------------------------------------------------
# NAVIGATION
# ----------------------------------------------------------------------------
st.title("🚗 Car listings in Senegal")
st.sidebar.title("Menu")
page = st.sidebar.radio(
    "Go to",
    ["Scrape data", "Raw data (Web Scraper)", "Dashboard", "Evaluation forms"],
)

if page == "Scrape data":
    page_scrape()
elif page == "Raw data (Web Scraper)":
    page_raw()
elif page == "Dashboard":
    page_dashboard()
else:
    page_forms()
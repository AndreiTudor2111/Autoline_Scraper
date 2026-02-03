import streamlit as st
import pandas as pd
import sqlite3
import subprocess
import os
import sys
from PIL import Image

# Page Config
st.set_page_config(page_title="Autoline.ro Scraper", page_icon="🚛", layout="wide")

# Constants
DB_PATH = "listings.db"
SCREENSHOT_DIR = "screenshots"
PYTHON_EXE = sys.executable

# --- Ensure Playwright Browsers are Installed (Streamlit Cloud Fix) ---
try:
    subprocess.run([PYTHON_EXE, "-m", "playwright", "install", "chromium"], check=True)
    print("Playwright browsers installed.")
except Exception as e:
    print(f"Error installing playwright browsers: {e}")

# --- Helper Functions ---
def get_data():
    if not os.path.exists(DB_PATH):
        return pd.DataFrame()
    
    try:
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query("SELECT * FROM listings ORDER BY id DESC", conn)
        conn.close()
        return df
    except Exception as e:
        st.error(f"Error reading database: {e}")
        return pd.DataFrame()

def run_scraper(category_path, category_code, brand, model, year, km, engine_cc, max_results):
    cmd = [PYTHON_EXE, "autoline_scrape_v2.py"]
    
    # Add arguments strictly
    cmd.extend(["--category_path", category_path])
    cmd.extend(["--category_code", category_code])
    
    if brand:
        cmd.extend(["--brand", brand])
    if model:
        cmd.extend(["--model", model])
    if year:
        cmd.extend(["--year", str(year)])
    if km and km > 0:
        cmd.extend(["--km", str(km)])
    if engine_cc and engine_cc > 0:
        cmd.extend(["--engine_cc", str(engine_cc)])
        
    cmd.extend(["--max_results", str(max_results)])
    
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')

# --- Header ---
st.title("🚛 Autoline.ro Scraper Dashboard")
st.markdown("Search for trucks or cars, scrape details, view data, and inspect screenshots.")

# --- Sidebar: Configuration ---
with st.sidebar:
    st.header("Search Configuration")
    
    # Category Selection
    cat_type = st.radio("Vehicle Type", ["Trucks (Cap Tractoare)", "Cars (Autoturisme)"])
    
    if cat_type == "Trucks (Cap Tractoare)":
        default_path = "cap-tractoare"
        default_code = "c42"
    else:
        default_path = "automobile"
        default_code = "c1169"
        
    # Allows overriding for specific brand logic if user wants manual control
    use_manual_cat = st.checkbox("Advanced: Manual Category Code", value=False)
    
    if use_manual_cat:
        category_path = st.text_input("Category Path URL", value=default_path)
        category_code = st.text_input("Category Code", value=default_code)
        st.caption("E.g., `automobile/Audi` and `c1169tm5298`")
    else:
        # Dynamic handling for known major brands could go here, but keep simple for now
        # If user types "Audi", suggest they use manual or rely on base filter?
        # The V2 script now has pre-filtering, so base path "automobile" + brand "Audi" works OK usually,
        # but specific category is faster.
        if cat_type == "Cars (Autoturisme)":
            st.info("Tip: For best results with cars, scraping the main 'automobile' category might be slow. Use manual codes for specific brands if needed.")
        
        category_path = default_path
        category_code = default_code

    st.divider()
    
    brand = st.text_input("Brand", placeholder="e.g. DAF, Audi")
    model = st.text_input("Model", placeholder="e.g. XF, A5")
    
    col1, col2 = st.columns(2)
    with col1:
        year = st.number_input("Year (Exact)", min_value=1990, max_value=2026, value=None, placeholder="Any")
    with col2:
        max_results = st.slider("Max Results", 1, 50, 5)
        
    col3, col4 = st.columns(2)
    with col3:
         km = st.number_input("Mileage (~50k margin)", min_value=0, step=10000, value=None)
    with col4:
         engine_cc = st.number_input("Engine cc (Exact)", min_value=0, step=100, value=None)

    st.divider()
    
    if st.button("Start Scraping", type="primary", use_container_width=True):
        if not brand and not model and not year and not use_manual_cat:
            st.warning("Please add some filters to avoid scraping random list pages.")
        else:
            with st.status("Scraping in progress..."):
                process = run_scraper(category_path, category_code, brand, model, year, km, engine_cc, max_results)
                
                # Stream output
                log_placeholder = st.empty()
                full_logs = ""
                for line in process.stdout:
                    full_logs += line
                    log_placeholder.code(full_logs[-1000:], language="text") # Show last 1000 chars
                
                process.wait()
                
                if process.returncode == 0:
                    st.success("Scraping Complete!")
                    st.rerun()
                else:
                    st.error("Scraping failed.")
                    st.text(process.stderr.read())

# --- Main Results Area ---

# Tabs
tab1, tab2 = st.tabs(["📊 Data Table", "🖼️ Screenshot Gallery"])

df = get_data()

with tab1:
    if df.empty:
        st.info("No data in database. Run a search from the sidebar.")
    else:
        st.write(f"Found **{len(df)}** listings.")
        
        # Display DataFrame with link configuration
        st.dataframe(
            df,
            column_config={
                "link": st.column_config.LinkColumn("Listing URL"),
                "screenshot_path": st.column_config.TextColumn("Screenshot File"),
            },
            use_container_width=True,
            hide_index=True
        )
        
        # Download button
        csv = df.to_csv(index=False).encode('utf-8')
        st.download_button("Download CSV", csv, "autoline_data.csv", "text/csv")

with tab2:
    if df.empty:
        st.info("No screenshots available.")
    else:
        # Gallery Grid
        cols = st.columns(3)
        
        # Sort by latest first
        for idx, row in df.iterrows():
            with cols[idx % 3]:
                # Card container
                with st.container(border=True):
                    # Load Image
                    img_path = row['screenshot_path']
                    if img_path and os.path.exists(img_path):
                        try:
                            image = Image.open(img_path)
                            st.image(image, use_column_width=True)
                        except:
                            st.text("Image Error")
                    else:
                        st.text("No Image")
                    
                    st.markdown(f"**{row['title'][:50]}...**")
                    st.caption(f"{row['price']} | {row['year']} | {row['km']} km")
                    st.link_button("View Listing", row['link'])

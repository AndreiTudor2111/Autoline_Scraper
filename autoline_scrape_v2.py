import argparse
import sys
import time
import random
import re
import sqlite3
import os
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

# --- Constants ---
BASE_URL_DEFAULT = "https://autoline.ro"
DEFAULT_CATEGORY_PATH = "cap-tractoare"
DEFAULT_CATEGORY_CODE = "c42"
DB_NAME = "listings.db"
SCREENSHOT_DIR = "screenshots"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Fix unicode output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

# --- Database ---
def setup_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            brand TEXT,
            model TEXT,
            year INTEGER,
            km INTEGER,
            price TEXT,
            engine_cc INTEGER,
            country TEXT,
            link TEXT UNIQUE,
            screenshot_path TEXT,
            scraped_at TEXT
        )
    ''')
    conn.commit()
    return conn

def save_to_db(conn, data):
    try:
        c = conn.cursor()
        c.execute('''
            INSERT OR IGNORE INTO listings 
            (title, brand, model, year, km, price, engine_cc, country, link, screenshot_path, scraped_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            data.get('title'),
            data.get('brand_filter'), # Store the brand we filtered for, or inferred
            data.get('model_filter'),
            data.get('year'),
            data.get('mileage_km'),
            data.get('price_text'),
            data.get('engine_cc'),
            data.get('country'),
            data.get('listing_url'),
            data.get('screenshot_path'),
            data.get('scraped_at_utc')
        ))
        conn.commit()
        return c.rowcount > 0 # Returns True if inserted, False if ignored (duplicate)
    except sqlite3.Error as e:
        print(f"[DB ERROR] {e}")
        return False

# --- Helpers ---
def clean_text(text):
    if not text:
        return ""
    return " ".join(text.split())

def parse_int(text):
    if not text:
        return None
    digits = re.sub(r'[^\d]', '', text)
    if not digits:
        return None
    return int(digits)

def build_start_url(category_path, category_code, year):
    if year:
        return f"{BASE_URL_DEFAULT}/-/{category_path}/{year}--{category_code}ym{year}"
    return f"{BASE_URL_DEFAULT}/-/{category_path}--{category_code}"

# --- Scraping Logic ---
def run_scraper(args):
    # Setup
    conn = setup_db()
    Path(SCREENSHOT_DIR).mkdir(parents=True, exist_ok=True)
    
    with sync_playwright() as p:
        # Launch Browser
        browser = p.chromium.launch(headless=True) # Set headless=False to watch
        context = browser.new_context(
            user_agent=USER_AGENT,
            viewport={'width': 1280, 'height': 800},
            locale="ro-RO"
        )
        page = context.new_page()
        
        start_url = build_start_url(args.category_path, args.category_code, args.year)
        print(f"--- Autoline Scraper V2 (Playwright + DB) ---")
        print(f"Start URL: {start_url}")
        
        try:
            page.goto(start_url, timeout=60000)
        except Exception as e:
            print(f"[CRITICAL] Failed to load start page: {e}")
            return

        matches_count = 0
        
        for page_num in range(1, args.pages + 1):
            if matches_count >= args.max_results:
                break
                
            print(f"\nScanning Page {page_num}...")
            # Wait for list to load
            try:
                page.wait_for_selector("a[href*='/-/'" + "]", timeout=10000)
            except:
                print("Timeout waiting for list items.")
            
            # Find candidates on current page
            # We treat them as 'candidates' to click into.
            # However, Playwright elements expire if we navigate away and back.
            # So we extract URLs first.
            
            # Robust Selector for URLs (similar to V1)
            # Find all links that look like ad details
            # href contains "/vanzare/" or "/licitatie/" and ends with digits
            link_locators = page.locator("a[href*='/-/vanzare/'], a[href*='/-/licitatie/']").all()
            
            candidate_urls = []
            seen_urls = set()
            
            for link in link_locators:
                href = link.get_attribute("href")
                if not href: continue
                
                # Check regex for valid ID at end
                if not re.search(r"--\d+$", href):
                    continue
                
                # Pre-filter by URL text or Link Text to avoid visiting wrong brands
                link_text = link.inner_text().lower()
                href_lower = href.lower()
                
                if args.brand:
                    # Check if brand is in URL or Text
                    if args.brand.lower() not in link_text and args.brand.lower() not in href_lower:
                        continue
                        
                if args.model:
                     # Check if model is in URL or Text
                     # Model might be tricky (space vs dash), strict check might miss.
                     # But basic check helps.
                     if args.model.lower() not in link_text and args.model.lower() not in href_lower:
                         continue

                full_url = href if href.startswith("http") else BASE_URL_DEFAULT + href
                
                if full_url not in seen_urls:
                    seen_urls.add(full_url)
                    candidate_urls.append(full_url)
            
            print(f"Found {len(candidate_urls)} unique potential items on page.")
            
            # Process Candidates
            for url in candidate_urls:
                if matches_count >= args.max_results:
                    break
                    
                # Optimization: We can't easily filter by Text on the list page without
                # complex DOM traversal which is flaky.
                # However, visiting every link is slow.
                # Let's try to grab the title text from the link element BEFORE navigating?
                # No, we already lost the reference if we just stored URLs.
                # We'll visit the page. It's safer for screenshots anyway.
                
                print(f"  > Visiting: {url} ...")
                
                # Rate limit
                time.sleep(random.uniform(0.8, 1.6))
                
                new_page = context.new_page()
                try:
                    new_page.goto(url, timeout=45000)
                    
                    # 1. Extract Data from Detail Page
                    title = new_page.title()
                    
                    # Check Access Denied
                    if "Access Denied" in title or "403" in title:
                        print("[CRITICAL] Access Denied detected.")
                        sys.exit(1)
                        
                    # Extract raw text for filtering
                    body_text = new_page.inner_text("body").lower()
                    
                    # --- Filtering ---
                    # Brand
                    if args.brand and args.brand.lower() not in body_text:
                        print("    [Skip] Brand mismatch")
                        new_page.close()
                        continue
                        
                    # Model
                    if args.model and args.model.lower() not in body_text:
                        print("    [Skip] Model mismatch")
                        new_page.close()
                        continue
                        
                    # Year (try to find specific Year field, else regex)
                    # Selector for year usually: li containing 'An' or 'Manuf. year'
                    # We'll use the flexible regex on body text for safety
                    item_year = None
                    year_matches = re.findall(r'\b(199\d|20\d\d)\b', body_text)
                    if year_matches:
                        item_year = int(year_matches[0])
                        
                    if args.year:
                        if item_year != args.year:
                             # Try looking harder? No, strict filter.
                             # If we didn't find a year, we assume mismatch if strict.
                             if not item_year: # Maybe strictly parsed?
                                 pass 
                             elif item_year != args.year:
                                 print(f"    [Skip] Year {item_year} != {args.year}")
                                 new_page.close()
                                 continue
                    
                    # KM
                    item_km = None
                    km_match = re.search(r'(\d[\d\.\s]*)\s?km', body_text, re.IGNORECASE)
                    if km_match:
                        item_km = parse_int(km_match.group(1))
                        
                    if args.km and item_km:
                        if not (args.km - 50000 <= item_km <= args.km + 50000):
                            print(f"    [Skip] Km {item_km} out of range")
                            new_page.close()
                            continue
                            
                    # Engine CC
                    # Look specifically for engine specs
                    item_engine = None
                    cc_match = re.search(r'(\d[\d\.\s]*)\s?cm[3³]', body_text, re.IGNORECASE)
                    if cc_match:
                        val = parse_int(cc_match.group(1))
                        if val and 500 < val < 30000:
                            item_engine = val
                            
                    if args.engine_cc and item_engine:
                        # Allow slight variance? User said "exact match by default"
                        if item_engine != args.engine_cc:
                             print(f"    [Skip] Engine {item_engine} != {args.engine_cc}")
                             new_page.close()
                             continue

                    # --- If we are here, it's a MATCH! ---
                    
                    # Extract Price
                    price_text = "N/A"
                    # Try selector
                    try:
                        price_el = new_page.locator("[class*='price'], [class*='cost']").first
                        if price_el.count() > 0:
                            price_text = clean_text(price_el.inner_text())
                    except: pass
                    
                    # Extract Country
                    # Look for location flag or text
                    country = "Unknown"
                    try:
                        # Autoline often has "Locație: Romania" or similar
                        # Or a flag icon container
                        loc_el = new_page.locator("span[class*='location'], div[class*='location']").first
                        if loc_el.count() > 0:
                            country = clean_text(loc_el.inner_text())
                    except: pass
                    
                    # Screenshot
                    clean_title = re.sub(r'[\\/*?:"<>|]', "", title[:50]).strip()
                    timestamp = int(time.time())
                    screenshot_filename = f"{clean_title}_{timestamp}.png"
                    screenshot_path = os.path.join(SCREENSHOT_DIR, screenshot_filename)
                    
                    new_page.screenshot(path=screenshot_path)
                    print(f"    [MATCH] Saved screenshot: {screenshot_filename}")

                    # Save to DB
                    item_data = {
                        "title": clean_text(title),
                        "brand_filter": args.brand or "",
                        "model_filter": args.model or "",
                        "year": item_year,
                        "mileage_km": item_km,
                        "price_text": price_text,
                        "engine_cc": item_engine,
                        "country": country,
                        "listing_url": url,
                        "screenshot_path": screenshot_path,
                        "scraped_at_utc": datetime.now(timezone.utc).isoformat()
                    }
                    
                    if save_to_db(conn, item_data):
                        print("    [DB] Saved to database.")
                        matches_count += 1
                    else:
                        print("    [DB] Duplicate entry skipped.")
                        
                except Exception as e:
                    print(f"    [Error] Processing Detail Page: {e}")
                finally:
                    new_page.close()
            
            # Pagination
            # Check for generic "Next" link
            try:
                # Click next page? Or just build URL?
                # Building URL is safer/faster than clicking and waiting for reload without full SPA support
                 if "?" in start_url:
                     next_url = f"{start_url}&page={page_num + 1}"
                 else:
                     next_url = f"{start_url}?page={page_num + 1}"
                     
                 page.goto(next_url)
            except Exception:
                print("End of pages or error navigating.")
                break

        browser.close()
        conn.close()
        print("\n--- Done. Check 'listings.db' and 'screenshots/' folder. ---")

def main():
    parser = argparse.ArgumentParser(description="Autoline Scraper V2 (Playwright)")
    parser.add_argument("--category_path", default=DEFAULT_CATEGORY_PATH)
    parser.add_argument("--category_code", default=DEFAULT_CATEGORY_CODE)
    parser.add_argument("--brand")
    parser.add_argument("--model")
    parser.add_argument("--year", type=int)
    parser.add_argument("--km", type=int)
    parser.add_argument("--engine_cc", type=int)
    parser.add_argument("--pages", type=int, default=1)
    parser.add_argument("--max_results", type=int, default=30)
    
    args = parser.parse_args()
    run_scraper(args)

if __name__ == "__main__":
    main()

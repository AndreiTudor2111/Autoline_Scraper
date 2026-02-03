import argparse
import requests
from bs4 import BeautifulSoup
import time
import random
import csv
import re
import sys
from urllib.parse import urljoin
from datetime import datetime, timezone

# Fix unicode output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

# --- Constants ---
BASE_URL_DEFAULT = "https://autoline.ro"
DEFAULT_CATEGORY_PATH = "cap-tractoare"
DEFAULT_CATEGORY_CODE = "c42"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "ro-RO,ro;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
}
SLEEP_MIN = 0.8
SLEEP_MAX = 1.6

# --- Stats ---
stats = {
    "scanned": 0,
    "candidates": 0,
    "matches": 0,
    "start_time": None
}

def clean_text(text):
    if not text:
        return ""
    return " ".join(text.split())

def parse_int(text):
    """Parses integers from strings like '796.000 km', '12 400', 'EUR 15.000'."""
    if not text:
        return None
    # Remove non-digit characters
    digits = re.sub(r'[^\d]', '', text)
    if not digits:
        return None
    return int(digits)

def build_start_url(category_path, category_code, year):
    """
    Constructs the starting URL.
    Pattern: https://autoline.ro/-/{category_path}--{category_code}
    Or with year: https://autoline.ro/-/{category_path}/{year}--{category_code}ym{year}
    """
    if year:
        # e.g., https://autoline.ro/-/cap-tractoare/2018--c42ym2018
        # Note: formatting might vary, but we follow the user prompt's suggestion.
        # It's safer to stick to the base category and filter locally if strictly required,
        # but the prompt asked to try this URL pattern.
        return f"{BASE_URL_DEFAULT}/-/{category_path}/{year}--{category_code}ym{year}"
    
    return f"{BASE_URL_DEFAULT}/-/{category_path}--{category_code}"

def fetch(url):
    """Fetches a URL with rate limiting and error handling."""
    delay = random.uniform(SLEEP_MIN, SLEEP_MAX)
    time.sleep(delay)
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
    except requests.RequestException as e:
        print(f"[ERROR] Request failed: {e}")
        return None

    if response.status_code == 403:
        print("\n[CRITICAL] Access Denied (403). Possible strict scraper blocking or Captcha.")
        print("Stopping immediately to avoid ban.")
        sys.exit(1)
        
    if response.status_code != 200:
        print(f"[WARN] Status code {response.status_code} for {url}")
        return None

    # Simple check for captcha text in response logic could be added here if known pattern
    if "captcha" in response.url.lower():
        print("\n[CRITICAL] Captcha detected in URL redirection.")
        sys.exit(1)

    return response.text

def parse_engine_cc(detail_url):
    """
    Fetches detail page and extracts engine capacity.
    Look for patterns like: 'motor de 10677 cm3', '12.400cm3', etc.
    """
    html = fetch(detail_url)
    if not html:
        return None
    
    soup = BeautifulSoup(html, 'html.parser')
    text_content = soup.get_text(" ", strip=True)
    
    # Regex for Engine CC
    # Matches: number followed by optional space then cm3/cm³
    # We want to be lenient with spacing and surrounding text
    # Examples: "12 400 cm3", "10677cm3", "12.777 cm³"
    
    # Strategy 1: Look for specific keywords + number
    # "Cylinders", "Cilindree", "Motor", "Engine"
    
    # Strategy 2: just find X cm3 pattern and assume it is the engine size
    # Pattern: \d+[., ]?\d* ?cm[3³]
    
    matches = re.findall(r'(\d[\d\.\s]*)\s?cm[3³]', text_content, re.IGNORECASE)
    
    for match in matches:
        val = parse_int(match)
        if val and 500 < val < 30000: # Sanity check for truck engine size (e.g. 0.5L to 30L)
            return val
            
    return None

def parse_results_page(html):
    """Parses a search result page and returns a list of candidate dictionaries."""
    soup = BeautifulSoup(html, 'html.parser')
    candidates = []
    
    # Strategy 1: Look for specific class names (autoline often uses 'adv-item', 'ticket-item', 'offer-item')
    items = soup.find_all(attrs={"class": re.compile(r"adv-item|ticket-item|offer-item")})
    
    # Strategy 2: If no items found by class, find by link pattern
    if not items:
        # Look for links containing /vanzare/ or /licitatie/ and ending with ID (digits)
        # Link format: /-/vanzare/...--\d+
        seen_parents = set()
        # Regex: /-/ (vanzare|licitatie) / .* -- \d+ (end of string or query/hash)
        link_candidates = soup.find_all('a', href=re.compile(r"/-/(vanzare|licitatie)/.*--\d+"))
        items = []
        for link in link_candidates:
            # We want the container. Usually it's a few levels up.
            # Step up until we find a block element (div/article) that looks like a card?
            # Or just take the 3rd parent.
            # Let's try to find the closest div that contains this link and also contains a price-like element.
            
            # Simple heuristic: The direct parent of the title link is often a header, parent of header is container.
            try:
                # Iterate up max 5 levels to find a likely container
                curr = link
                container = None
                for _ in range(5):
                    if curr.parent is None: break
                    curr = curr.parent
                    # Check if this parent might be a card
                    # It should have some text length and maybe a class
                    if curr.name in ['div', 'article', 'li']:
                        # Check if it has price or other links? 
                        # Let's just assume unique div parents of title links are cards
                        container = curr
                        # If it has a specific class, better.
                        if curr.get('class') and any('item' in c for c in curr.get('class')):
                            break
                
                if container and container not in seen_parents:
                    items.append(container)
                    seen_parents.add(container)
            except Exception:
                continue

    if not items:
        print("[WARN] No items found on page. The structure might have changed.")
        # Debug: print a snippet of HTML to help diagnose if we were to see logs
        # print(html[:500])

    for item in items:
        # Title & URL
        # We need to find the MAIN link in this container.
        # It usually contains the title text.
        title_tag = item.find('a', href=re.compile(r"/-/(vanzare|licitatie)/.*--\d+"))
        
        if not title_tag:
            continue
            
        listing_url = title_tag['href']
        if not listing_url.startswith('http'):
            listing_url = urljoin(BASE_URL_DEFAULT, listing_url)
            
        title = clean_text(title_tag.get_text())
        
        # Price
        # Look for price class or patterns like "€" or names
        price_tag = item.find(attrs={"class": re.compile(r"price|cost|value")})
        if not price_tag:
            # Try finding text with currency
            price_elem = item.find(string=re.compile(r"EUR|RON|€"))
            if price_elem:
                price_tag = price_elem.parent
        
        price_text = clean_text(price_tag.get_text()) if price_tag else "N/A"
        
        # Details (Year, Km, Location)
        # Often these are in a specific specifications block or just text in the card
        # We'll traverse the text of the item to find patterns if structured extraction fails
        item_text = item.get_text(" ", strip=True) 
        
        # Year
        year = None
        # Look for 4 digit year starting from 1990-2026
        # Use regex on strict boundaries to avoid picking up prices
        year_matches = re.findall(r'\b(199\d|20\d\d)\b', item_text)
        if year_matches:
            # Pick the one that looks most like a manufacture year (often first or before "year")
            # If multiple, usually the first valid one is the year of the vehicle
            year = int(year_matches[0])
            
        # Km
        mileage_km = None
        # Look for patterns like "250 000 km", "250.000km"
        km_match = re.search(r'(\d[\d\.\s]*)\s?km', item_text, re.IGNORECASE)
        if km_match:
            mileage_km = parse_int(km_match.group(1))
            
        # Location
        # Usually separate icon or class
        location_tag = item.find(attrs={"class": re.compile(r"location|region|flag")})
        location_text = clean_text(location_tag.get_text()) if location_tag else ""
        if not location_text:
            # Try to guess from text if end of string or separated
            pass
            
        candidates.append({
            "title": title,
            "listing_url": listing_url,
            "price_text": price_text,
            "year": year,
            "mileage_km": mileage_km,
            "location_text": location_text,
            "raw_text": item_text # for debugging or further filtering
        })
        
    stats["scanned"] += len(items)
    return candidates

def apply_text_filters(candidate, brand_filter, model_filter, year_filter, km_filter, km_tolerance=50000):
    """
    Applies initial strict/loose filters on the listing data.
    Returns True if it's a candidate for detail scraping.
    """
    text_search_space = (candidate["title"] + " " + candidate["raw_text"]).lower()
    
    # 1. Brand Filter
    if brand_filter:
        if brand_filter.lower() not in text_search_space:
            return False
            
    # 2. Model Filter
    if model_filter:
        if model_filter.lower() not in text_search_space:
            return False
            
    # 3. Year Filter
    if year_filter:
        # Use parsed year if available, else look in text
        if candidate["year"]:
            if candidate["year"] != year_filter:
                return False
        else:
            # If parsing failed, double check text for string match of year
            if str(year_filter) not in text_search_space:
                return False

    # 4. Mileage Filter
    if km_filter:
        km = candidate["mileage_km"]
        if km is None:
            # If we want to be strict: return False. 
            # If we want to be lenient (maybe pattern missed): return False (safer for specific requests)
            return False 
        
        min_km = km_filter - km_tolerance
        max_km = km_filter + km_tolerance
        if not (min_km <= km <= max_km):
            return False
            
    return True

def main():
    parser = argparse.ArgumentParser(description="Autoline.ro Scraper")
    parser.add_argument("--category_path", default=DEFAULT_CATEGORY_PATH, help="URL component for category (e.g., cap-tractoare)")
    parser.add_argument("--category_code", default=DEFAULT_CATEGORY_CODE, help="URL component for code (e.g., c42)")
    parser.add_argument("--brand", help="Filter by brand (case insensitive)")
    parser.add_argument("--model", help="Filter by model (case insensitive)")
    parser.add_argument("--year", type=int, help="Filter by exact year")
    parser.add_argument("--km", type=int, help="Target mileage in km")
    parser.add_argument("--engine_cc", type=int, help="Target engine capacity in cm3")
    parser.add_argument("--pages", type=int, default=1, help="Number of pages to scrape")
    parser.add_argument("--max_results", type=int, default=30, help="Stop after finding N matches")
    parser.add_argument("--out", default="autoline_results.csv", help="Output CSV file")
    
    args = parser.parse_args()
    
    # Initialize
    stats["start_time"] = datetime.now(timezone.utc)
    base_start_url = build_start_url(args.category_path, args.category_code, args.year)
    results = []
    
    print(f"--- Autoline Scraper Started ---")
    print(f"Goal: {args.category_path} | Filter: {args.brand or 'All'} {args.model or ''} | Year: {args.year or 'Any'}")
    print(f"Max Pages: {args.pages} | Max Results: {args.max_results}")
    print(f"Starting URL: {base_start_url}")
    
    current_url = base_start_url
    
    for page_num in range(1, args.pages + 1):
        if len(results) >= args.max_results:
            break
            
        print(f"\nScanning Page {page_num}...")
        html = fetch(current_url)
        if not html:
            print("Failed to fetch page, stopping.")
            break
            
        candidates = parse_results_page(html)
        print(f"Found {len(candidates)} raw items on page.")
        
        for cand in candidates:
            if len(results) >= args.max_results:
                break
                
            # Step 1: Basic Filters (Brand, Model, Year, Km)
            if apply_text_filters(cand, args.brand, args.model, args.year, args.km):
                stats["candidates"] += 1
                
                # Step 2: Engine CC Filter (Requires Request)
                engine_cc = None
                if args.engine_cc:
                    # Only fetch if we really need to check engine_cc and haven't found it yet 
                    # (unlikely to be on main page usually)
                    print(f"  > Checking detail for candidate: {cand['title'][:40]}...")
                    engine_cc = parse_engine_cc(cand['listing_url'])
                    cand['engine_cc'] = engine_cc
                    
                    if engine_cc != args.engine_cc:
                         # Strict exact match for engine_cc as requested
                         # Prompt: "Filter exact match by default."
                        continue
                else:
                    # If user didn't request engine filter, we might still want to grab it?
                    # Prompt says: "DATA TO OUTPUT... engine_cc (int or None)"
                    # "For engine_cc, fetch the detail page...". 
                    # This implies we SHOULD fetch detail page for matches to get the data, 
                    # even if not filtering by it? 
                    # Prompt: "Keep requests minimal: only open listing detail pages for candidates that already match..."
                    # So yes, if it matches other filters, we fetch detail to get engine_cc.
                    
                    # Optimization: If we already filtered by Engine CC above, we have it.
                    # If we didn't filter, we still need to get it for the CSV output.
                    print(f"  > Fetching details (Engine CC) for match: {cand['title'][:40]}...")
                    engine_cc = parse_engine_cc(cand['listing_url'])
                    cand['engine_cc'] = engine_cc

                # If we got here, it's a match
                cand['scraped_at_utc'] = datetime.now(timezone.utc).isoformat()
                results.append(cand)
                stats["matches"] += 1
                print(f"  [MATCH] {cand['title']} | {cand['price_text']}")
                
        # Pagination
        # Locate 'next' button
        # class 'page-link' and text 'Următoare' or icon
        # Or just append param ?page=X
        # Prompt: "Try to detect 'Următoare' link; if not found, try adding '?page=2'..."
        
        soup = BeautifulSoup(html, 'html.parser')
        next_link = soup.find('a', string=re.compile(r"Următoare|Next", re.I))
        if not next_link:
             # Try finding via class
             next_link = soup.find('a', attrs={"rel": "next"})
             
        if next_link and next_link.has_attr('href'):
            next_url = next_link['href']
            if not next_url.startswith('http'):
                current_url = urljoin(BASE_URL_DEFAULT, next_url)
            else:
                current_url = next_url
        else:
             # Fallback manual pagination construction
             if "?" in base_start_url:
                 current_url = f"{base_start_url}&page={page_num + 1}"
             else:
                 current_url = f"{base_start_url}?page={page_num + 1}"
                 
    # --- Output ---
    print(f"\n--- Scrape Complete ---")
    print(f"Scanned: {stats['scanned']} listings")
    print(f"Candidates (Pre-detail): {stats['candidates']}")
    print(f"Final Matches: {len(results)}")
    
    if results:
        # Save CSV
        keys = ["title", "listing_url", "price_text", "year", "mileage_km", "location_text", "engine_cc", "scraped_at_utc"]
        with open(args.out, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=keys, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(results)
        print(f"Saved results to: {args.out}")
        
        # Preview Top 5
        print("\n--- Top 5 Matches ---")
        for i, res in enumerate(results[:5]):
            print(f"{i+1}. {res['title']}")
            print(f"   Price: {res['price_text']} | Km: {res['mileage_km']} | Year: {res['year']}")
            print(f"   Engine: {res['engine_cc']} cm3")
            print(f"   URL: {res['listing_url']}\n")
    else:
        print("No matches found.")

if __name__ == "__main__":
    main()

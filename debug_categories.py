from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto("https://autoline.ro/-/automobile--c1169")
    
    # Find Audi link
    audi_link = page.get_by_role("link", name="Audi", exact=True).first
    if audi_link.count() == 0:
        # Try finding by text
        audi_link = page.locator("a", has_text="Audi").first
        
    if audi_link.count() > 0:
        print(f"Found Audi Link: {audi_link.get_attribute('href')}")
    else:
        print("Audi link not found")
        
    browser.close()

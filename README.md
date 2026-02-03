# Autoline Scraper & Dashboard 🚛

A full-stack scraping solution for [Autoline.ro](https://autoline.ro), built with **Python**, **Playwright**, and **Streamlit**.

## Features
-   **Scraper**: Automated data collection using `Playwright` to handle dynamic content.
-   **Smart Filtering**: Filters by Brand, Model, Year, Mileage, and Engine Capacity.
-   **Database**: Stores results in a local `SQLite` database (`listings.db`).
-   **Visuals**: Automatically captures and saves **screenshots** of listing pages.
-   **Dashboard**: A modern UI built with `Streamlit` to search, control the scraper, and visualize results.

## Project Structure
-   `app.py`: The Streamlit Dashboard entry point.
-   `autoline_scrape_v2.py`: Core scraping logic (Playwright + SQLite).
-   `autoline_scrape.py`: Legacy version (Requests-based, CSV only).
-   `view_db.py`: Helper script to inspect the database via console.

## Installation

1.  **Clone the repository** (if applicable) or download source.
2.  **Install Dependencies**:
    ```bash
    pip install playwright streamlit pandas Pillow requests beautifulsoup4
    playwright install chromium
    ```

## Usage

### 1. GUI (Recommended)
Launch the dashboard:
```bash
streamlit run app.py
```
Open your browser at `http://localhost:8501`.

### 2. Headerless / CLI
Run the scraper directly from the terminal:
```bash
python autoline_scrape_v2.py --brand "Volvo" --year 2020 --max_results 10
```

## Database
The project uses **SQLite** (`listings.db`) for simplicity and portability. No setup required.
-   To view data: Use the Dashboard or any SQLite viewer (e.g., DB Browser for SQLite).

## License
MIT

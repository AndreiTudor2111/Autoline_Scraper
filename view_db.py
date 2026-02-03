import sqlite3
import sys

# Fix unicode output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

def view_db():
    conn = sqlite3.connect('listings.db')
    c = conn.cursor()
    
    try:
        c.execute("SELECT * FROM listings")
        rows = c.fetchall()
        
        # Get column names
        names = [description[0] for description in c.description]
        
        if not rows:
            print("Database is empty.")
            return

        print(f"Total Rows: {len(rows)}\n")
        
        # Print header
        print(" | ".join(names))
        print("-" * 100)
        
        for row in rows:
            # Format row for readability
            row_str = " | ".join(str(x) for x in row)
            print(row_str)
            
    except sqlite3.Error as e:
        print(f"Error reading database: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    view_db()

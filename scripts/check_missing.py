import pandas as pd
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DOWNLOADS = ROOT / "downloads"
REPORTS = ROOT / "reports"

def check_missing():
    # Read Excel
    df = pd.read_excel(DATA / 'controle_incidentes_baixar.xlsx')
    if 'numero' not in df.columns:
        print("Error: Column 'numero' not found in Excel file.")
        return

    excel_numbers = set(df['numero'].astype(str).str.strip())

    # List downloads
    downloads_dir = str(DOWNLOADS)
    if not os.path.exists(downloads_dir):
        print(f"Error: Directory '{downloads_dir}' not found.")
        return

    downloaded_numbers = set()
    for filename in os.listdir(downloads_dir):
        if filename.endswith('.pdf'):
            # Extract number, handling _restricted
            # Regex to capture the number at the start of the filename
            match = re.match(r'^(\d+)(?:_restricted)?\.pdf$', filename)
            if match:
                downloaded_numbers.add(match.group(1))

    # Find missing
    missing_numbers = sorted(list(excel_numbers - downloaded_numbers))
    
    print(f"Total in Excel: {len(excel_numbers)}")
    print(f"Total downloaded: {len(downloaded_numbers)}")
    print(f"Missing count: {len(missing_numbers)}")
    
    if missing_numbers:
        print("\nMissing numbers:")
        for num in missing_numbers:
            print(num)
        
        # Save to CSV
        missing_df = pd.DataFrame(missing_numbers, columns=['numero'])
        REPORTS.mkdir(parents=True, exist_ok=True)
        missing_df.to_csv(REPORTS / 'missing_incidents.csv', index=False)
        print(f"\nMissing numbers saved to 'reports/missing_incidents.csv'")
    else:
        print("\nNo missing numbers found!")

if __name__ == "__main__":
    check_missing()

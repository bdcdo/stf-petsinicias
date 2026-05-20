import pandas as pd
import os
import glob
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = ROOT / "downloads"
REPORTS = ROOT / "reports"

def generate_report():
    # 1. Load failed incidents
    failed_file = REPORTS / 'failed_incidents.csv'
    if os.path.exists(failed_file):
        failed_df = pd.read_csv(failed_file)
    else:
        failed_df = pd.DataFrame(columns=['incident', 'reason'])

    # 2. Find restricted incidents
    downloads_dir = str(DOWNLOADS)
    restricted_files = glob.glob(os.path.join(downloads_dir, '*_restricted.txt'))
    
    restricted_data = []
    for file_path in restricted_files:
        filename = os.path.basename(file_path)
        incident_number = filename.replace('_restricted.txt', '')
        
        # Read the reason from the file
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                reason = f.read().strip()
        except Exception:
            reason = "Restricted (Unknown reason)"
            
        if not reason:
            reason = "Restricted"
            
        restricted_data.append({'incident': incident_number, 'reason': reason})
        
    restricted_df = pd.DataFrame(restricted_data)
    
    # 3. Combine
    # Ensure incident is string in both to match
    failed_df['incident'] = failed_df['incident'].astype(str)
    if not restricted_df.empty:
        restricted_df['incident'] = restricted_df['incident'].astype(str)
        
    combined_df = pd.concat([failed_df, restricted_df], ignore_index=True)
    
    # Remove duplicates (if any incident is in both lists, keep one, maybe prefer the restricted one as it's more specific?)
    # Let's just drop duplicates by incident
    combined_df.drop_duplicates(subset=['incident'], keep='last', inplace=True)
    
    # 4. Save
    REPORTS.mkdir(parents=True, exist_ok=True)
    output_file = REPORTS / 'relatorio_erros_restritos.xlsx'
    combined_df.to_excel(output_file, index=False)
    print(f"Report generated: {output_file}")
    print(f"Total entries: {len(combined_df)}")
    print(f"  - Failed: {len(failed_df)}")
    print(f"  - Restricted: {len(restricted_df)}")

if __name__ == "__main__":
    generate_report()

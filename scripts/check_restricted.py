import os
import glob
import logging
from batch_download_peticoes import download_pdf, get_headers, BASE_URL, DOWNLOADS

# Configure logging (it might be configured by the import, but good to be sure or override)
# We'll use a separate log file for this check to avoid cluttering the main log if it's running?
# Actually, the user might want to see it in the same place.
# But since we import batch_download_peticoes, its basicConfig runs. 
# Let's just get the logger.
logger = logging.getLogger("check_restricted")
# Ensure we see output
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def check_restricted_incidents():
    # 1. Identify existing _restricted.txt files
    downloads_dir = str(DOWNLOADS)
    restricted_files = glob.glob(os.path.join(downloads_dir, '*_restricted.txt'))

    if not restricted_files:
        print("No restricted files found.")
        return

    print(f"Found {len(restricted_files)} restricted incidents to re-check.")

    # Configuration (shared with the main script)
    headers = get_headers()
    base_url = BASE_URL

    for file_path in restricted_files:
        # Extract incident number
        filename = os.path.basename(file_path)
        incident_number = filename.replace('_restricted.txt', '')
        
        print(f"Checking incident {incident_number}...")
        
        # Remove the restricted marker so download_pdf tries again
        try:
            os.remove(file_path)
        except OSError as e:
            print(f"Error removing {file_path}: {e}")
            continue

        # Attempt download
        # download_pdf returns (success, message)
        try:
            success, message = download_pdf(incident_number, base_url, headers)
            
            if success:
                print(f"SUCCESS: Incident {incident_number} downloaded successfully.")
            else:
                print(f"FAILED: Incident {incident_number} failed again. Reason: {message}")
                # If it failed, download_pdf might have re-created the restricted file 
                # if it found it was restricted. Or it might have just failed.
                # If it was restricted, the file should exist again.
                if os.path.exists(file_path):
                     print(f"  -> Confirmed restricted.")
                else:
                     print(f"  -> Failed but not marked restricted again (maybe other error).")
                     
        except Exception as e:
            print(f"EXCEPTION processing {incident_number}: {e}")

if __name__ == "__main__":
    check_restricted_incidents()

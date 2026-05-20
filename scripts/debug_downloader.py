import logging
import time
from batch_download_peticoes import (
    request_with_retry,
    find_best_pdf_link,
    download_pdf,
    get_headers,
    BASE_URL,
    DEBUG,
)
from bs4 import BeautifulSoup
import requests
from urllib.parse import urljoin
import os

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("debug_downloader")

def debug_download(incident_number):
    headers = get_headers()
    base_url = BASE_URL
    page_url = f"{base_url}{incident_number}"
    
    print(f"Testing download for {incident_number} with improved expect header...")
    
    data = {
        "zone": "web_unlocker1",
        "url": page_url,
        "format": "raw",
        "country": 'br'
    }
    
    # Improved expect header: wait for tdTree which contains the document tree
    request_headers = headers.copy()
    # We wait for tdTree OR form1, but let's try being specific for tdTree first
    # If tdTree is not found, it might timeout, which is fine for this test.
    request_headers['x-unblock-expect'] = '{"element": "#tdTree"}'
    
    print(f"Requesting {page_url}...")
    response = request_with_retry(
        "https://api.brightdata.com/request", 
        headers=request_headers, 
        json_data=data, 
        method='POST',
        retries=1
    )
    
    if not response or response.status_code != 200:
        print(f"Failed to fetch page. Status: {response.status_code if response else 'None'}")
        return

    print(f"Page fetched. Size: {len(response.text)}")
    
    soup = BeautifulSoup(response.text, 'html.parser')
    
    # Check if tdTree is present
    td_tree = soup.find(id="tdTree")
    if td_tree:
        print("SUCCESS: #tdTree found!")
    else:
        print("FAILURE: #tdTree NOT found.")
        
    # Try to find link
    pdf_link, link_text = find_best_pdf_link(soup)
    if pdf_link:
        print(f"Found PDF link: {link_text} -> {pdf_link}")
    else:
        print("No PDF link found.")
        # Check for restricted text
        text = soup.get_text()
        if "Visualização restrita" in text:
            print("Detected 'Visualização restrita'")
        elif "Documento excluído" in text:
            print("Detected 'Documento excluído'")
        else:
            print("No restricted message detected.")

    # Save debug html
    debug_file = DEBUG / f"debug_test_{incident_number}.html"
    with open(debug_file, "w") as f:
        f.write(response.text)
    print(f"Saved {debug_file}")

if __name__ == "__main__":
    # Test with the incidents found in debug directory
    debug_download("2224694")
    debug_download("1730325")

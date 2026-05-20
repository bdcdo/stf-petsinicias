import pandas as pd
import requests
from bs4 import BeautifulSoup
import os
import random
import time
import re
from pathlib import Path
from tqdm import tqdm
from urllib.parse import urljoin
from urllib3.util.retry import Retry
from requests.adapters import HTTPAdapter
import concurrent.futures
import logging
from dotenv import load_dotenv

# Project paths anchored to the repository root, so the scripts work
# regardless of the current working directory.
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DOWNLOADS = ROOT / "downloads"
DEBUG = ROOT / "debug"
REPORTS = ROOT / "reports"
LOGS = ROOT / "logs"
for _dir in (DOWNLOADS, DEBUG, REPORTS, LOGS):
    _dir.mkdir(parents=True, exist_ok=True)

# Load BRIGHTDATA_TOKEN from a local .env file (never committed).
load_dotenv(ROOT / ".env")

BASE_URL = (
    "https://redir.stf.jus.br/estfvisualizadorpub/jsp/"
    "consultarprocessoeletronico/ConsultarProcessoEletronico.jsf"
    "?seqobjetoincidente="
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOGS / "batch_download.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def get_headers():
    """
    Builds the BrightData API headers, reading the token from the
    BRIGHTDATA_TOKEN environment variable (set it in a local .env file).
    """
    token = os.environ.get("BRIGHTDATA_TOKEN")
    if not token:
        raise RuntimeError(
            "BRIGHTDATA_TOKEN não definido. Copie .env.example para .env "
            "e preencha o token da API do BrightData."
        )
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

def get_session_with_retries():
    """
    Returns a requests session with retry logic for direct requests.
    Note: This is useful if we make direct requests. For BrightData API, 
    we implement a custom retry loop.
    """
    session = requests.Session()
    retries = Retry(total=3, backoff_factor=1, status_forcelist=[500, 502, 503, 504])
    session.mount('https://', HTTPAdapter(max_retries=retries))
    return session

def find_best_pdf_link(soup):
    """
    Finds the best available PDF link based on a priority list.
    Priority:
    1. "Petição inicial"
    2. "Volume - 1" (and variations)
    3. "Volume 1"
    """
    priority_terms = [
        "Petição inicial",
        "Volume - 1",
        "Volume 1",
        "Volume - parte 01",
        "Volume - Parte 01",
        "Inteiro teor do acórdão" # Fallback if nothing else
    ]
    
    # First pass: look for exact matches in priority order (case-insensitive)
    for term in priority_terms:
        for link in soup.find_all('a'):
            if link.text and term.lower() in link.text.lower():
                return link.get('href'), link.text.strip()
                
    return None, None

def request_with_retry(url, headers, json_data=None, method='POST', retries=3, timeout=180):
    """
    Helper to make requests with retries, specifically for BrightData or general requests.
    Checks for BrightData specific error headers even if status code is 200.
    """
    for attempt in range(retries):
        try:
            if method == 'POST':
                response = requests.post(url, headers=headers, json=json_data, timeout=timeout)
            else:
                response = requests.get(url, headers=headers, timeout=timeout)
                
            # Check for BrightData specific errors that might come with 200 OK
            brd_error = response.headers.get('x-brd-error') or response.headers.get('x-luminati-error')
            brd_status = response.headers.get('x-brd-status-code')
            
            if brd_error:
                logger.warning(f"    BrightData Error ({attempt+1}/{retries}): {brd_error}")
                time.sleep(2 * (attempt + 1))
                continue
                
            if brd_status and int(brd_status) >= 500:
                logger.warning(f"    BrightData Status {brd_status} ({attempt+1}/{retries})...")
                time.sleep(2 * (attempt + 1))
                continue

            if response.status_code == 200:
                return response
            elif response.status_code in [500, 502, 503, 504]:
                logger.warning(f"    Server error {response.status_code}, retrying ({attempt+1}/{retries})...")
                time.sleep(2 * (attempt + 1))
            else:
                # For 4xx errors, probably don't retry unless we know it's flaky
                return response
        except requests.exceptions.RequestException as e:
            logger.warning(f"    Network error: {e}, retrying ({attempt+1}/{retries})...")
            time.sleep(2 * (attempt + 1))
            
    return None

def download_pdf(incident_number, base_url, headers):
    output_file = str(DOWNLOADS / f'{incident_number}.pdf')
    restricted_file = str(DOWNLOADS / f'{incident_number}_restricted.txt')
    
    # Check if marked as restricted
    if os.path.exists(restricted_file):
        # logger.info(f"Skipping incident {incident_number}: Marked as restricted.")
        return True, "Restricted (Previously marked)"

    # Check if file already exists and is valid (e.g. > 1KB)
    if os.path.exists(output_file) and os.path.getsize(output_file) > 0:
        # Check if it's a valid PDF header just to be sure
        try:
            with open(output_file, 'rb') as f:
                header = f.read(4)
                if header == b'%PDF':
                    # logger.info(f"Skipping incident {incident_number}: Valid PDF exists.")
                    return True, "Already exists"
                else:
                    logger.warning(f"  Warning: Existing file {incident_number}.pdf is not a valid PDF. Re-downloading.")
        except Exception:
            pass

    # logger.info(f"Processing incident {incident_number}...")
    
    # Construct URL
    page_url = f"{base_url}{incident_number}"
    
    # Step 1: Fetch the main page using BrightData with Retries and Validation
    max_page_retries = 3
    soup = None
    
    for page_attempt in range(max_page_retries):
        data = {
            "zone": "web_unlocker1",
            "url": page_url,
            "format": "raw",
            "country": 'br'
        }
        
        # Add expect header to wait for the main form which contains the content
        request_headers = headers.copy()
        request_headers['x-unblock-expect'] = '{"element": "#tdTree"}'
        
        response = request_with_retry(
            "https://api.brightdata.com/request", 
            headers=request_headers, 
            json_data=data, 
            method='POST',
            retries=2
        )
        
        if not response or response.status_code != 200:
            status = response.status_code if response else "No response"
            logger.warning(f"  Warning: Error fetching page for {incident_number}: {status}. Retrying ({page_attempt+1}/{max_page_retries})...")
            time.sleep(2)
            continue
            
        # Validate Page Content
        if not response.text or len(response.text) < 500: # Arbitrary small size check
             logger.warning(f"  Warning: Page content too short ({len(response.text)} bytes) for {incident_number}. Retrying ({page_attempt+1}/{max_page_retries})...")
             time.sleep(2)
             continue
             
        # Parse HTML
        current_soup = BeautifulSoup(response.text, 'html.parser')
        
        # Check for specific invalid states (like empty body if that's a thing, or just no links)
        # For now, let's assume if find_best_pdf_link returns nothing, it MIGHT be a bad load, 
        # but it also might be a restricted page.
        # Let's check for "Visualização restrita" or similar first.
        page_text = current_soup.get_text()
        if "Visualização restrita" in page_text or "Documento excluído" in page_text:
             soup = current_soup
             break # Valid "failure" state, don't retry
             
        # If no specific status and content looks suspiciously empty (e.g. no form1), retry
        if not current_soup.find(id="form1"):
             # It might be a different page structure, but let's log it
             # logger.warning(f"  Warning: #form1 not found for {incident_number}. Content might be invalid.")
             pass # Decide if we want to retry here. Let's rely on link finding.

        soup = current_soup
        break
    
    if not soup:
        logger.error(f"  Error fetching page for {incident_number}: Failed after {max_page_retries} attempts.")
        return False, "Page fetch error: No response or invalid content"

    # Step 2: Find the link
    pdf_link, link_text = find_best_pdf_link(soup)
    
    if pdf_link:
        # Construct the full PDF URL
        full_pdf_url = urljoin(page_url, pdf_link)
        
        # logger.info(f"  Found PDF URL: {full_pdf_url} (Link text: {link_text})")

        # Step 3: Download the PDF using BrightData
        pdf_data = {
            "zone": "web_unlocker1",
            "url": full_pdf_url,
            "format": "raw",
            "country": 'br'
        }
        
        # Internal retry loop for PDF download specifically for 0-byte issues
        max_pdf_retries = 3
        for pdf_attempt in range(max_pdf_retries):
            pdf_response = request_with_retry(
                "https://api.brightdata.com/request",
                headers=headers,
                json_data=pdf_data,
                method='POST',
                retries=2 # Fewer retries here since we have an outer loop
            )
            
            if pdf_response and pdf_response.status_code == 200:
                content_len = len(pdf_response.content)
                if content_len == 0:
                    logger.warning(f"  Warning: Downloaded PDF is empty (0 bytes) for {incident_number}. Retrying ({pdf_attempt+1}/{max_pdf_retries})...")
                    time.sleep(2)
                    continue # Retry
                
                # Check for restricted access message in content
                if content_len < 1000 and b"Documento de acesso restrito" in pdf_response.content:
                    logger.info(f"  Incident {incident_number} is restricted. Saving marker file.")
                    with open(restricted_file, 'w') as f:
                        f.write("Restricted access")
                    return False, "Restricted access (in PDF content)"
                
                # Check if content is HTML error page OR the viewer wrapper
                # The viewer wrapper often has <embed ... type="application/pdf"> or similar
                content_start = pdf_response.content[:500].lower()
                if b"<!doctype html" in content_start or b"<html" in content_start:
                    
                    # Check if it's the specific viewer wrapper
                    if b"application/pdf" in content_start and b"<embed" in content_start:
                         logger.warning(f"  Warning: Received HTML viewer wrapper instead of PDF for {incident_number}. Retrying ({pdf_attempt+1}/{max_pdf_retries})...")
                         time.sleep(2)
                         continue
                    
                    logger.error(f"  Error: Server returned HTML content instead of PDF for {incident_number} (Link: {link_text}).")
                    # Save as debug html
                    debug_dir = str(DEBUG)
                    os.makedirs(debug_dir, exist_ok=True)
                    with open(os.path.join(debug_dir, f'error_content_{incident_number}.html'), 'wb') as f:
                        f.write(pdf_response.content)
                    
                    # If it's a generic HTML error, maybe retry? 
                    # If it's the "Visualização restrita" page inside the PDF link, we should stop.
                    if b"visualiza" in content_start and b"restrita" in content_start:
                        return False, "Restricted (HTML response)"
                        
                    # Otherwise, retry
                    time.sleep(2)
                    continue

                # Ensure downloads directory exists
                os.makedirs(DOWNLOADS, exist_ok=True)
                
                temp_output = output_file + ".tmp"
                with open(temp_output, 'wb') as f:
                    f.write(pdf_response.content)
                
                file_size = os.path.getsize(temp_output)
                
                # Validate file content
                is_valid_pdf = False
                if file_size > 0:
                    with open(temp_output, 'rb') as f:
                        header = f.read(4)
                        if header == b'%PDF':
                            is_valid_pdf = True
                        else:
                            # Read a bit more to see what it is
                            f.seek(0)
                            content_preview = f.read(100)
                            logger.error(f"  Error: Downloaded file is not a PDF. Header: {content_preview}")
                
                if is_valid_pdf:
                    os.rename(temp_output, output_file)
                    # logger.info(f"  PDF downloaded: {output_file} ({file_size} bytes) [Source: {link_text}]")
                    return True, "Success"
                else:
                    logger.error(f"  Error: Invalid PDF downloaded for {incident_number} ({file_size} bytes).")
                    if os.path.exists(temp_output):
                        os.remove(temp_output)
                    # Don't retry immediately if it's invalid content unless we think it's transient. 
                    # Usually invalid content (HTML) is handled above. 
                    # If it's just garbage bytes, maybe retry? Let's retry.
                    continue 
            else:
                status = pdf_response.status_code if pdf_response else "No response"
                logger.error(f"  Failed to download PDF for {incident_number}. Status: {status}")
                # Retry if status is bad (though request_with_retry handles some)
        
        # If we get here, all retries failed
        logger.error(f"  Failed to download PDF for {incident_number} after {max_pdf_retries} attempts.")
        
        # Save debug info for the last attempt if it was empty or failed
        if pdf_response and len(pdf_response.content) == 0:
             # Save debug info
            debug_dir = str(DEBUG)
            os.makedirs(debug_dir, exist_ok=True)
            
            # Save main page source
            with open(os.path.join(debug_dir, f'debug_{incident_number}_empty_pdf_source.html'), 'w', encoding='utf-8') as f:
                f.write(response.text)
                
            # Save headers
            with open(os.path.join(debug_dir, f'debug_{incident_number}_empty_pdf_headers.txt'), 'w', encoding='utf-8') as f:
                for k, v in pdf_response.headers.items():
                    f.write(f"{k}: {v}\n")
                    
            logger.info(f"  Saved debug info to {debug_dir}/debug_{incident_number}_empty_pdf_*.html/txt")

        return False, "Failed to download PDF after retries"

    else:
        # Check for specific "excluded" or "restricted" messages for better logging
        page_text = soup.get_text()
        status_msg = ""
        is_restricted = False
        
        if "Documento excluído" in page_text:
            status_msg = "Documento excluído"
            is_restricted = True
        elif "visualização restrita" in page_text.lower():
            status_msg = "Visualização restrita"
            is_restricted = True
        elif "Ausência de peça eletrônica" in page_text:
            status_msg = "Ausência de peça eletrônica"
            is_restricted = True
            
        if is_restricted:
            logger.info(f"  Target link not found for {incident_number}. Status: {status_msg}")
            with open(restricted_file, 'w') as f:
                f.write(status_msg)
            return False, f"Restricted: {status_msg}"
            
        logger.warning(f"  Target link not found for {incident_number}.")

        # Save the HTML response for debugging
        debug_dir = str(DEBUG)
        os.makedirs(debug_dir, exist_ok=True)
        debug_file = os.path.join(debug_dir, f'debug_{incident_number}.html')
        with open(debug_file, 'w', encoding='utf-8') as f:
            f.write(response.text)
        # logger.info(f"  Saved HTML response to {debug_file}")
        return False, "Link not found"

def main():
    headers = get_headers()
    base_url = BASE_URL

    logger.info("Starting batch download process...")
    print("Loading Excel file...")
    try:
        df = pd.read_excel(DATA / 'controle_incidentes_baixar.xlsx')
    except Exception as e:
        logger.error(f"Error reading Excel file: {e}")
        return

    if 'numero' not in df.columns:
        logger.error("Column 'numero' not found in Excel file.")
        return
        
    # Filter for valid numbers (drop NaNs if any)
    valid_incidents = df['numero'].dropna().unique().tolist()
    logger.info(f"Found {len(valid_incidents)} valid incidents.")
    
    # Use ALL valid incidents
    selected_incidents = valid_incidents
    
    # For testing purposes, you might want to limit this, but for "production" we use all.
    # selected_incidents = valid_incidents[:2] # Uncomment for quick test
    
    logger.info(f"Queued {len(selected_incidents)} incidents for download.")
    
    success_count = 0
    failed_incidents = []
    
    # Parallel execution with 10 workers
    MAX_WORKERS = 10
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Submit all tasks
        future_to_incident = {executor.submit(download_pdf, incident, base_url, headers): incident for incident in selected_incidents}
        
        # Process results as they complete
        for future in tqdm(concurrent.futures.as_completed(future_to_incident), total=len(selected_incidents), desc="Downloading"):
            incident = future_to_incident[future]
            try:
                success, message = future.result()
                if success:
                    success_count += 1
                else:
                    failed_incidents.append({'incident': incident, 'reason': message})
            except Exception as exc:
                logger.error(f"  Exception for {incident}: {exc}")
                failed_incidents.append({'incident': incident, 'reason': str(exc)})
        
    logger.info(f"Batch processing complete. Successfully downloaded {success_count}/{len(selected_incidents)} files.")
    
    # Save failed incidents report
    if failed_incidents:
        failed_df = pd.DataFrame(failed_incidents)
        failed_df.to_csv(REPORTS / 'failed_incidents.csv', index=False)
        logger.info(f"Saved {len(failed_incidents)} failed incidents to reports/failed_incidents.csv")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
DergiPark Journal Explorer

Discovers and catalogs all journals available on DergiPark by scraping
the journal exploration pages. Outputs a CSV file ready for archive scraping.

Author: Alper Tunga Şahiner
"""

import csv
import json
import random
import re
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, Optional, Tuple

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

# Import configuration
import sys
sys.path.append(str(Path(__file__).parent.parent))
from config import (
    JOURNAL_JSON, JOURNAL_CSV, PUBLISHER_JSON,
    JOURNAL_EXPLORER_WORKERS, TIMEOUT, MAX_RETRIES, 
    DELAY_BETWEEN_REQUESTS, HEADERS, JOURNAL_EXPLORE_URL
)


class DergiParkExplorer:
    """
    Explores and collects metadata for all journals on DergiPark.
    
    This class handles:
    - Pagination through journal listing pages
    - Extraction of journal names, IDs, and publishers
    - Parallel processing for efficiency
    - Graceful shutdown and progress saving
    - Export to both JSON and CSV formats
    """
    
    def __init__(self) -> None:
        """Initialize the explorer with output paths and session management."""
        # Thread-local session store for connection pooling
        self._local = threading.local()
        
        # Shutdown flag for graceful termination
        self._shutdown = False
        
        # Setup signal handlers
        self._handle_signals()
        
        # Data stores
        self.total_journals_expected = 0
        self.journals = {}  # journal_id -> journal_name
        self.publisher_info = {}  # journal_id -> publisher_name
        
        print("🚀 DERGIPARK JOURNAL EXPLORER INITIALIZED")
        print(f"📁 Output: {JOURNAL_CSV}")
    
    def _handle_signals(self) -> None:
        """Setup handlers for graceful shutdown on interrupt signals."""
        def _graceful_exit(signum, frame):
            if not self._shutdown:
                print("\n⚠️  Shutdown requested... saving progress.")
                self._shutdown = True
                self.save_results()
            else:
                print("\n❌ Forced quit.")
                sys.exit(1)
        
        signal.signal(signal.SIGINT, _graceful_exit)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _graceful_exit)
    
    def _session(self) -> requests.Session:
        """
        Get or create thread-local HTTP session.
        
        Returns:
            requests.Session: Configured session for this thread
        """
        if not hasattr(self._local, "session"):
            s = requests.Session()
            s.headers.update(HEADERS)
            self._local.session = s
        return self._local.session
    
    def safe_get(self, url: str) -> Optional[requests.Response]:
        """
        Make HTTP request with exponential backoff retry logic.
        
        Args:
            url: Target URL to fetch
            
        Returns:
            Response object if successful, None otherwise
        """
        session = self._session()
        
        for attempt in range(1, MAX_RETRIES + 1):
            if self._shutdown:
                return None
                
            try:
                # Add jitter to backoff to avoid thundering herd
                if attempt > 1:
                    backoff = min(2 ** (attempt - 1), 30)
                    jitter = random.uniform(0.5, 1.5) * backoff
                    time.sleep(jitter)
                
                response = session.get(url, timeout=TIMEOUT)
                response.raise_for_status()
                
                # Check for verification/captcha pages
                if "verification" in response.url or "captcha" in response.text.lower():
                    raise ValueError("Detected verification/captcha page")
                
                return response
                
            except Exception as e:
                if attempt == MAX_RETRIES:
                    print(f"\n[error] Failed after {MAX_RETRIES} attempts: {url} - {str(e)}")
                    return None
        
        return None
    
    def extract_journals(self, content: bytes) -> Tuple[Dict, Dict]:
        """
        Extract journal information from HTML page content.
        
        Args:
            content: Raw HTML content from page
            
        Returns:
            Tuple of (journals_dict, publisher_dict)
        """
        soup = BeautifulSoup(content, 'html.parser')
        journals_on_page = {}
        publisher_info = {}
        
        # Find all journal rows in the table
        journal_rows = soup.select("table.table tbody tr")
        
        for row in journal_rows:
            try:
                # Extract journal link and name
                journal_link = row.select_one("h5 a")
                if not journal_link:
                    continue
                
                journal_name = journal_link.text.strip()
                journal_url = journal_link.get('href', '')
                
                # Extract journal ID from URL
                match = re.search(r'/pub/([a-zA-Z0-9_-]+)', journal_url)
                if not match:
                    continue
                    
                journal_id = match.group(1)
                
                # Extract publisher information
                publisher_elem = row.select_one("h6")
                publisher = publisher_elem.text.strip() if publisher_elem else ""
                
                # Store if we have both ID and name
                if journal_id and journal_name:
                    journals_on_page[journal_id] = journal_name
                    publisher_info[journal_id] = publisher
            
            except Exception as e:
                print(f"\n[error] Error processing journal row: {e}")
                continue
        
        return journals_on_page, publisher_info
    
    def process_page(self, page_num: int, total_pages: int) -> Dict:
        """
        Process a single page of journal listings.
        
        Args:
            page_num: Page number to process
            total_pages: Total number of pages (for context)
            
        Returns:
            Dict with page results including journals and any errors
        """
        url = f"{JOURNAL_EXPLORE_URL}?page={page_num}"
        
        try:
            response = self.safe_get(url)
            if not response:
                return {
                    'page': page_num,
                    'journals': {},
                    'publisher_info': {},
                    'error': "Failed to fetch page"
                }
            
            # Extract journals from the page
            journals_on_page, publisher_info = self.extract_journals(response.content)
            
            return {
                'page': page_num,
                'journals': journals_on_page,
                'publisher_info': publisher_info
            }
            
        except Exception as e:
            return {
                'page': page_num,
                'journals': {},
                'publisher_info': {},
                'error': str(e)
            }
    
    def explore_journals(self) -> Tuple[Dict, Dict]:
        """
        Main exploration method - discovers all journals across all pages.
        
        Returns:
            Tuple of (all_journals_dict, all_publishers_dict)
        """
        # Fetch first page to get total count
        print("Fetching first page to get journal count...")
        response = self.safe_get(JOURNAL_EXPLORE_URL)
        if not response:
            raise Exception("Failed to fetch first page")
        
        # Parse HTML to extract total journal count
        soup = BeautifulSoup(response.content, 'html.parser')
        title_element = soup.select_one(".kt-portlet__head-title")
        
        if title_element and title_element.small:
            total_journals_text = title_element.small.text.strip()
            try:
                self.total_journals_expected = int(total_journals_text)
                print(f"Found {self.total_journals_expected} total journals")
            except ValueError:
                print(f"Could not parse journal count from: {total_journals_text}")
                self.total_journals_expected = 2500  # Fallback estimate
        
        # Process first page
        journals_first_page, publisher_first_page = self.extract_journals(response.content)
        self.journals.update(journals_first_page)
        self.publisher_info.update(publisher_first_page)
        
        # Calculate total pages (100 journals per page)
        total_pages = (self.total_journals_expected + 99) // 100
        print(f"Will fetch {total_pages} pages")
        
        # Process remaining pages in parallel
        remaining_pages = list(range(2, total_pages + 1))
        
        # Progress bar for visual feedback
        pbar = tqdm(total=len(remaining_pages), desc="Fetching journal pages")
        
        # Parallel processing with thread pool
        with ThreadPoolExecutor(max_workers=JOURNAL_EXPLORER_WORKERS) as executor:
            future_to_page = {
                executor.submit(self.process_page, page, total_pages): page 
                for page in remaining_pages
            }
            
            # Process results as they complete
            for future in as_completed(future_to_page):
                if self._shutdown:
                    break
                    
                page_num = future_to_page[future]
                
                try:
                    result = future.result()
                    if 'error' not in result:
                        self.journals.update(result['journals'])
                        self.publisher_info.update(result['publisher_info'])
                    else:
                        print(f"\nError on page {page_num}: {result.get('error')}")
                except Exception as e:
                    print(f"\nException for page {page_num}: {e}")
                
                pbar.update(1)
                time.sleep(DELAY_BETWEEN_REQUESTS / JOURNAL_EXPLORER_WORKERS)
        
        pbar.close()
        
        print(f"\nCollected {len(self.journals)} journals (expected {self.total_journals_expected})")
        return self.journals, self.publisher_info
    
    def save_results(self) -> None:
        """Save collected journal data to JSON and CSV files."""
        # Save comprehensive JSON with metadata
        json_output = {
            "sets": [],
            "journals": self.journals,
            "total_expected": self.total_journals_expected,
            "timestamp": time.time()
        }
        
        with open(JOURNAL_JSON, 'w', encoding='utf-8') as f:
            json.dump(json_output, f, indent=2, ensure_ascii=False)
            
        print(f"💾 Saved JSON: {JOURNAL_JSON}")
        
        # Save CSV in format expected by archive scraper
        with open(JOURNAL_CSV, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(['journal_id', 'journal_name', 'journal_url'])
            
            for journal_id, journal_name in self.journals.items():
                writer.writerow([
                    journal_id,
                    journal_name,
                    f"https://dergipark.org.tr/en/pub/{journal_id}"
                ])
                
        print(f"💾 Saved CSV: {JOURNAL_CSV}")
        
        # Save publisher information separately
        with open(PUBLISHER_JSON, 'w', encoding='utf-8') as f:
            json.dump(self.publisher_info, f, indent=2, ensure_ascii=False)
            
        print(f"💾 Saved publisher info: {PUBLISHER_JSON}")
    
    def run(self) -> None:
        """Execute the complete journal exploration pipeline."""
        try:
            print("\n=== DERGIPARK JOURNAL EXPLORER ===")
            print(f"⚙️  Using {JOURNAL_EXPLORER_WORKERS} workers")
            print(f"⏱️  Request timeout {TIMEOUT}s, retries {MAX_RETRIES}")
            
            # Explore and collect journal data
            self.explore_journals()
            
            # Save results
            self.save_results()
            
            # Display sample output
            sample_count = min(10, len(self.journals))
            if sample_count > 0:
                print("\n📋 SAMPLE JOURNALS:")
                sample_items = sorted(list(self.journals.items()), key=lambda x: x[0])[:sample_count]
                for i, (j_id, j_name) in enumerate(sample_items):
                    pub = self.publisher_info.get(j_id, "Unknown")
                    print(f"   {i+1:2d}. {j_id:15} - {j_name} (Publisher: {pub})")
                
                if len(self.journals) > 10:
                    print(f"   ... and {len(self.journals) - 10} more")
            
            print(f"\n🎉 Successfully collected {len(self.journals)} journals!")
            print(f"✅ Ready for archive scraping (CSV file created)")
            
        except KeyboardInterrupt:
            print("\n⚠️  Interrupted. Saving progress...")
            self.save_results()
            print("Progress saved.")
        except Exception as e:
            print(f"\n❌ Fatal error: {e}")
            if self.journals:  # Save partial results
                self.save_results()
                print("Partial results saved.")


def main():
    """CLI entry point."""
    explorer = DergiParkExplorer()
    explorer.run()


if __name__ == "__main__":
    main()
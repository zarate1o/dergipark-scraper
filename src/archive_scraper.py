#!/usr/bin/env python3
"""
DergiPark Archive Scraper

Scrapes issue metadata from journal archive pages. Takes the CSV output
from journal_explorer.py and discovers all issues for each journal.

Author: Alper Tunga Şahiner
"""

import csv
import random
import re
import signal
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import requests
from bs4 import BeautifulSoup

# Import configuration
sys.path.append(str(Path(__file__).parent.parent))
from config import (
    JOURNAL_CSV, ISSUES_CSV, FAILED_JOURNALS_CSV, SUCCESS_JOURNALS_CSV,
    SCRAPER_DB, ARCHIVE_SCRAPER_WORKERS, MAX_ROUNDS, TIMEOUT, 
    MAX_RETRIES, DELAY_BETWEEN_REQUESTS, HEADERS, DERGIPARK_BASE
)


class DergiParkScraper:
    """
    Scrapes issue information from DergiPark journal archive pages.
    
    Features:
    - Resumable operation using SQLite database
    - Multi-round retry logic for failed journals
    - Handles redirects and journal ID changes
    - Tracks detailed statistics and errors
    - Exports results to CSV files
    """
    
    def __init__(self) -> None:
        """Initialize scraper with database and signal handlers."""
        # Thread-local session store
        self._local = threading.local()
        
        # Graceful shutdown flag
        self._shutdown = False

        self._init_db()
        self._handle_signals()

        # Runtime statistics
        self.stats = {
            "start_time": None,
            "total_journals": 0,
            "completed": 0,
            "failed": 0,
            "no_issues": 0,
            "total_issues": 0,
        }

        print("🚀 DERGIPARK ARCHIVE SCRAPER INITIALIZED")
        print(f"📁 Database: {SCRAPER_DB}")

    def _init_db(self) -> None:
        """
        Initialize SQLite database with necessary tables.
        Does not drop existing tables to allow resuming.
        """
        with sqlite3.connect(SCRAPER_DB) as conn:
            c = conn.cursor()

            # Journals tracking table
            c.execute("""
            CREATE TABLE IF NOT EXISTS journals (
                journal_id      TEXT PRIMARY KEY,
                journal_name    TEXT,
                archive_url     TEXT,
                status          TEXT DEFAULT 'pending',
                issues_found    INTEGER DEFAULT 0,
                error_message   TEXT,
                html_length     INTEGER DEFAULT 0,
                redirected_to   TEXT,
                attempt_count   INTEGER DEFAULT 0,
                last_updated    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                scraped_at      TIMESTAMP
            )""")

            # Issues data table
            c.execute("""
            CREATE TABLE IF NOT EXISTS issues (
                issue_url           TEXT PRIMARY KEY,
                journal_id          TEXT,
                original_journal_id TEXT,
                volume_info         TEXT,
                date_info           TEXT,
                scraped_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""")

            # Create indexes for performance
            c.execute("CREATE INDEX IF NOT EXISTS idx_journal_status ON journals(status)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_issue_journal ON issues(journal_id)")
            conn.commit()

    def _handle_signals(self) -> None:
        """Setup graceful shutdown on interrupt signals."""
        def _graceful(signum, frame):
            if not self._shutdown:
                print("\n⚠️  Shutdown requested… will finish current tasks.")
                self._shutdown = True
            else:
                print("\n❌ Forced quit.")
                sys.exit(1)

        signal.signal(signal.SIGINT, _graceful)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _graceful)

    def _session(self) -> requests.Session:
        """
        Get or create thread-local HTTP session.
        
        Returns:
            Configured requests.Session for this thread
        """
        if not hasattr(self._local, "sess"):
            s = requests.Session()
            s.headers.update(HEADERS)
            self._local.sess = s
        return self._local.sess

    def _safe_get(self, url: str) -> Optional[requests.Response]:
        """
        Make HTTP request with retry logic and error handling.
        
        Args:
            url: Target URL to fetch
            
        Returns:
            Response object if successful, None otherwise
        """
        sess = self._session()
        for attempt in range(1, MAX_RETRIES + 1):
            if self._shutdown:
                return None
            try:
                r = sess.get(url, timeout=TIMEOUT, allow_redirects=True)
                r.raise_for_status()
                
                # Validate response
                if len(r.content) < 500:
                    raise ValueError("response too small")
                if "search-verification" in r.url.lower() or "captcha" in r.text.lower():
                    raise ValueError("captcha/verification wall")
                    
                return r
            except Exception as exc:
                if attempt == MAX_RETRIES:
                    return None
                # Exponential backoff with jitter
                backoff = (2 ** attempt) + random.uniform(0.3, 1.3)
                time.sleep(backoff)
        return None

    def load_journals_csv(self) -> int:
        """
        Load journals from CSV into database.
        
        Returns:
            Number of journals loaded
            
        Raises:
            FileNotFoundError: If journal CSV doesn't exist
        """
        if not JOURNAL_CSV.exists():
            raise FileNotFoundError(f"CSV not found: {JOURNAL_CSV}")

        with open(JOURNAL_CSV, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = [
                (
                    row["journal_id"].strip(),
                    row["journal_name"].strip(),
                    f"{DERGIPARK_BASE}/en/pub/{row['journal_id'].strip()}/archive",
                )
                for row in reader
                if row.get("journal_id") and row.get("journal_name")
            ]

        with sqlite3.connect(SCRAPER_DB) as conn:
            conn.executemany(
                """INSERT OR IGNORE INTO journals
                   (journal_id, journal_name, archive_url)
                   VALUES (?, ?, ?)""",
                rows,
            )
            conn.commit()

        print(f"📚 Loaded {len(rows):,} journals into database.")
        return len(rows)

    def _pending(self) -> List[Dict]:
        """
        Query database for journals that need processing.
        
        Returns:
            List of journal dictionaries ready for scraping
        """
        with sqlite3.connect(SCRAPER_DB) as conn:
            cur = conn.execute("""
                SELECT journal_id, journal_name, archive_url, status, attempt_count
                FROM journals
                WHERE status IN ('pending','failed','no_issues')
                  AND attempt_count < ?
                ORDER BY journal_id
            """, (MAX_ROUNDS,))
            return [
                {
                    "journal_id": jid,
                    "journal_name": name,
                    "archive_url": url,
                }
                for jid, name, url, _, _ in cur.fetchall()
            ]

    def _scrape_journal(self, journal: Dict) -> int:
        """
        Scrape all issues from a single journal's archive page.
        
        Args:
            journal: Dict containing journal_id, journal_name, archive_url
            
        Returns:
            Number of issues found
        """
        jid = journal["journal_id"]
        aurl = journal["archive_url"]

        # Increment attempt counter
        with sqlite3.connect(SCRAPER_DB) as conn:
            conn.execute(
                "UPDATE journals SET attempt_count = attempt_count + 1 WHERE journal_id = ?",
                (jid,),
            )
            conn.commit()

        # Fetch archive page
        resp = self._safe_get(aurl)
        if not resp:
            self._mark_failed(jid, "no response or max retries reached")
            return 0

        soup = BeautifulSoup(resp.content, "html.parser")
        html_len = len(resp.text)

        # Track redirects and actual journal ID
        redirected_to = None
        actual_jid = jid
        if resp.url != aurl:
            redirected_to = resp.url
            m = re.search(r"/pub/([^/]+)/archive", resp.url)
            if m:
                actual_jid = m.group(1)

        # Extract issue information
        issues: List[Dict] = []
        for widget in soup.select("div.kt-widget-17"):
            link = widget.find("a", href=True)
            if not link:
                continue
            
            href = link["href"]
            # Normalize URL
            if href.startswith("//"):
                href = "https:" + href
            elif href.startswith("/"):
                href = DERGIPARK_BASE + href
            
            if "/issue/" not in href:
                continue

            # Extract volume information
            vol = widget.select_one("div.kt-widget-17__title")
            vol_txt = vol.get_text(strip=True) if vol else ""
            # Remove badges
            for badge in ("Current Issue", "Güncel Sayı", "Special Issue", "Özel Sayı"):
                vol_txt = vol_txt.replace(badge, "").strip()

            # Extract date information
            date_el = widget.select_one("div.kt-widget-17__sku")
            date_txt = date_el.get_text(strip=True) if date_el else ""

            issues.append({
                "issue_url": href,
                "journal_id": actual_jid,
                "original_journal_id": jid,
                "volume_info": vol_txt,
                "date_info": date_txt,
            })

        # Deduplicate issues by URL
        seen = set()
        uniq = [i for i in issues if not (i["issue_url"] in seen or seen.add(i["issue_url"]))]

        # Update database
        with sqlite3.connect(SCRAPER_DB) as conn:
            if uniq:
                conn.executemany(
                    """INSERT OR IGNORE INTO issues
                       (issue_url, journal_id, original_journal_id, volume_info, date_info)
                       VALUES (?, ?, ?, ?, ?)""",
                    [
                        (
                            i["issue_url"],
                            i["journal_id"],
                            i["original_journal_id"],
                            i["volume_info"],
                            i["date_info"],
                        )
                        for i in uniq
                    ],
                )

            status = "completed" if uniq else "no_issues"
            conn.execute(
                """UPDATE journals
                   SET status = ?, issues_found = ?, html_length = ?, redirected_to = ?,
                       scraped_at = CURRENT_TIMESTAMP, last_updated = CURRENT_TIMESTAMP
                   WHERE journal_id = ?""",
                (status, len(uniq), html_len, redirected_to, jid),
            )
            conn.commit()

        return len(uniq)

    def _mark_failed(self, jid: str, message: str) -> None:
        """
        Mark a journal as failed with error message.
        
        Args:
            jid: Journal ID
            message: Error description
        """
        with sqlite3.connect(SCRAPER_DB) as conn:
            conn.execute(
                """UPDATE journals
                   SET status = 'failed', error_message = ?, last_updated = CURRENT_TIMESTAMP
                   WHERE journal_id = ?""",
                (message[:500], jid),
            )
            conn.commit()

    def _print_progress(self) -> None:
        """Print real-time progress statistics to console."""
        total_done = (
            self.stats["completed"] + self.stats["failed"] + self.stats["no_issues"]
        )
        elapsed = max((datetime.now() - self.stats["start_time"]).total_seconds(), 0.1)
        rate = total_done / elapsed
        eta = (
            (self.stats["total_journals"] - total_done) / rate
            if rate and self.stats["total_journals"] > total_done
            else 0
        )
        success_rate = (
            100 * self.stats["completed"] / total_done if total_done else 0
        )
        avg_issue = self.stats["total_issues"] / max(self.stats["completed"], 1)

        print(
            "\r📊 {}/{} | ✅{:>4} ({:>5.1f}%) | ❌{:>3} | 🚫{:>3} | 📄{:>7,} | "
            "⚡{:>4.1f}/j | ETA {:>3.0f}m".format(
                total_done,
                self.stats["total_journals"],
                self.stats["completed"],
                success_rate,
                self.stats["failed"],
                self.stats["no_issues"],
                self.stats["total_issues"],
                avg_issue,
                eta / 60,
            ),
            end="",
            flush=True,
        )

    def _export_csvs(self) -> None:
        """Export database contents to CSV files."""
        with sqlite3.connect(SCRAPER_DB) as conn:
            # Export all issues
            pd.read_sql_query(
                "SELECT issue_url,journal_id,original_journal_id,volume_info,date_info,scraped_at "
                "FROM issues ORDER BY journal_id,issue_url",
                conn,
            ).to_csv(ISSUES_CSV, index=False, encoding="utf-8-sig")

            # Export successful journals
            pd.read_sql_query(
                "SELECT journal_id,journal_name,status,issues_found,redirected_to,scraped_at "
                "FROM journals WHERE status IN ('completed','no_issues') "
                "ORDER BY issues_found DESC",
                conn,
            ).to_csv(SUCCESS_JOURNALS_CSV, index=False, encoding="utf-8-sig")

            # Export failed journals
            pd.read_sql_query(
                "SELECT journal_id,journal_name,error_message,attempt_count,last_updated "
                "FROM journals WHERE status='failed'",
                conn,
            ).to_csv(FAILED_JOURNALS_CSV, index=False, encoding="utf-8-sig")

        print(
            f"\n💾 CSVs written: {ISSUES_CSV.name}, {SUCCESS_JOURNALS_CSV.name}, {FAILED_JOURNALS_CSV.name}"
        )

    def run(self) -> None:
        """Execute the complete archive scraping pipeline."""
        # Load journals from CSV
        self.load_journals_csv()

        self.stats["total_journals"] = self._total_journal_count()
        self.stats["start_time"] = datetime.now()

        print(f"\n⚙️  Using {ARCHIVE_SCRAPER_WORKERS} workers, {MAX_ROUNDS} total rounds.")
        print(f"⏱️  Request timeout {TIMEOUT}s, HTTP retries {MAX_RETRIES}")

        # Multi-round processing for resilience
        for round_no in range(1, MAX_ROUNDS + 1):
            journals = self._pending()
            if not journals:
                print("\n✅ Nothing left to do.")
                break

            print(f"\n\n🔄 ROUND {round_no}/{MAX_ROUNDS} — {len(journals):,} journals")

            with ThreadPoolExecutor(max_workers=ARCHIVE_SCRAPER_WORKERS) as pool:
                fut_to_journal = {
                    pool.submit(self._scrape_journal, j): j for j in journals
                }

                for fut in as_completed(fut_to_journal):
                    j = fut_to_journal[fut]
                    try:
                        cnt = fut.result()
                        if cnt:
                            self.stats["completed"] += 1
                            self.stats["total_issues"] += cnt
                        else:
                            status_now = self._status_of(j["journal_id"])
                            if status_now == "no_issues":
                                self.stats["no_issues"] += 1
                            elif status_now == "failed":
                                self.stats["failed"] += 1
                    except Exception as exc:
                        self.stats["failed"] += 1
                    finally:
                        self._print_progress()
                        time.sleep(DELAY_BETWEEN_REQUESTS / ARCHIVE_SCRAPER_WORKERS)

            print("\n🔁 Round finished.")

        self._export_csvs()
        self._final_stats()
        print("\n🎉 ARCHIVE SCRAPING COMPLETE. Check output directory for CSVs.")

    def _total_journal_count(self) -> int:
        """Get total number of journals in database."""
        with sqlite3.connect(SCRAPER_DB) as conn:
            cur = conn.execute("SELECT COUNT(*) FROM journals")
            return cur.fetchone()[0]

    def _status_of(self, jid: str) -> str:
        """Get current status of a journal."""
        with sqlite3.connect(SCRAPER_DB) as conn:
            cur = conn.execute("SELECT status FROM journals WHERE journal_id=?", (jid,))
            row = cur.fetchone()
            return row[0] if row else "unknown"

    def _final_stats(self) -> None:
        """Print comprehensive final statistics."""
        with sqlite3.connect(SCRAPER_DB) as conn:
            cur = conn.execute("""
                SELECT status,COUNT(*),SUM(issues_found),AVG(issues_found)
                FROM journals GROUP BY status
            """)
            print("\n" + "=" * 78)
            print("📊 FINAL STATISTICS")
            print("=" * 78)
            total_j, total_is = 0, 0
            for status, cnt, iss, avg in cur.fetchall():
                total_j += cnt
                total_is += iss or 0
                print(
                    f"{status.upper():>12}: {cnt:>6,} journals "
                    f"| {iss or 0:>7,} issues | {avg or 0:>4.1f} avg"
                )
            print("-" * 78)
            runtime = datetime.now() - self.stats["start_time"]
            speed = total_j / max(runtime.total_seconds() / 60, 0.1)
            print(
                f"TOTAL       : {total_j:>6,} journals | {total_is:>7,} issues "
                f"(⏱️ {runtime}, ⚡ {speed:>.1f} journals/min)"
            )
            print("=" * 78)


def main():
    """CLI entry point."""
    try:
        scraper = DergiParkScraper()
        scraper.run()
    except KeyboardInterrupt:
        print("\n⚠️  Interrupted. Progress saved.")
    except Exception as ex:
        print(f"\n❌ Fatal error: {ex}")


if __name__ == "__main__":
    main()
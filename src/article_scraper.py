#!/usr/bin/env python3
"""
DergiPark Article Scraper

Scrapes individual article metadata from issue pages. Takes the issues CSV
from archive_scraper.py and extracts article details including titles,
authors, and PDF links.

Author: Alper Tunga Şahiner
"""

import random
import signal
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Tuple

import pandas as pd
import requests
from bs4 import BeautifulSoup

# Import configuration
sys.path.append(str(Path(__file__).parent.parent))
from config import (
    ISSUES_CSV, ARTICLES_CSV, ARTICLES_DB, FAILED_ISSUES_CSV,
    ARTICLE_SCRAPER_WORKERS, BATCH_LIMIT, TIMEOUT, MAX_RETRIES,
    DELAY_BETWEEN_REQUESTS, MAX_ROUNDS, STUCK_MINUTES, HEADERS,
    DERGIPARK_BASE
)


class Harvester:
    """
    Harvests article metadata from DergiPark issue pages.
    
    Features:
    - Resumable operation with SQLite tracking
    - Handles stuck/stale in_progress items
    - Multi-round retry for failures
    - Batch processing for memory efficiency
    - Graceful shutdown with progress preservation
    """
    
    def __init__(self):
        """Initialize harvester with database and statistics tracking."""
        self.con = self._bootstrap_db()
        self.stop = False
        self.start = None
        self.local = threading.local()

        # Runtime counters
        self.ok = 0
        self.arts = 0
        self.fail = {"NET": 0, "CAPTCHA": 0, "TINY": 0, "EMPTY": 0}
        self.batch_size = 0

        # Global totals
        self.total_issues = self._total()
        self.done_global_start = self._done()

        # Setup signal handlers
        signal.signal(signal.SIGINT, self._sig)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, self._sig)

    def _sig(self, sig, frame):
        """Handle interrupt signals for graceful shutdown."""
        if not self.stop:
            self.stop = True
            print("\n⚠️  graceful shutdown…")
        else:
            sys.exit(1)

    def _bootstrap_db(self) -> sqlite3.Connection:
        """
        Initialize or connect to SQLite database.
        
        Returns:
            Database connection object
            
        Raises:
            FileNotFoundError: If issues CSV is missing
        """
        if not ISSUES_CSV.exists():
            raise FileNotFoundError(f"Issues CSV not found: {ISSUES_CSV}")

        con = sqlite3.connect(ARTICLES_DB, check_same_thread=False)
        cur = con.cursor()
        
        # Issue status tracking table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS issue_status(
                issue_url      TEXT PRIMARY KEY,
                status         TEXT DEFAULT 'pending',
                articles_found INTEGER DEFAULT 0,
                attempt_count  INTEGER DEFAULT 0,
                error_message  TEXT,
                last_updated   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""")
        
        # Articles data table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS articles(
                article_url TEXT PRIMARY KEY,
                issue_url   TEXT,
                article_id  TEXT,
                title       TEXT,
                authors     TEXT,
                pdf_url     TEXT,
                scraped_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(issue_url, article_id)
            )""")

        # Seed issues from CSV (only new ones)
        urls = pd.read_csv(ISSUES_CSV, usecols=["issue_url"])["issue_url"].dropna().unique()
        cur.executemany(
            "INSERT OR IGNORE INTO issue_status(issue_url) VALUES(?)",
            [(u,) for u in urls]
        )
        con.commit()
        
        return con

    def _total(self) -> int:
        """Get total number of issues to process."""
        return self.con.execute("SELECT COUNT(*) FROM issue_status").fetchone()[0]

    def _done(self) -> int:
        """Get number of successfully completed issues."""
        return self.con.execute(
            "SELECT COUNT(*) FROM issue_status WHERE status='done'"
        ).fetchone()[0]

    def _reset_stuck(self):
        """
        Reset stuck in_progress items back to pending.
        
        Issues stuck in 'in_progress' for longer than STUCK_MINUTES
        are assumed to have failed and reset for retry.
        """
        cutoff = datetime.utcnow() - timedelta(minutes=STUCK_MINUTES)
        self.con.execute("""
            UPDATE issue_status
            SET status='pending'
            WHERE status='in_progress' AND last_updated < ?""", 
            (cutoff,)
        )
        self.con.commit()

    def _claim_batch(self) -> List[str]:
        """
        Claim a batch of issues for processing.
        
        Returns:
            List of issue URLs ready to scrape
        """
        self._reset_stuck()
        cur = self.con.cursor()
        cur.execute(f"""
            SELECT issue_url FROM issue_status
            WHERE status='pending'
               OR (status='failed' AND attempt_count < {MAX_ROUNDS})
            LIMIT ?""", 
            (BATCH_LIMIT,)
        )
        urls = [r[0] for r in cur.fetchall()]
        
        # Mark as in_progress
        cur.executemany(
            "UPDATE issue_status SET status='in_progress' WHERE issue_url=?",
            [(u,) for u in urls]
        )
        self.con.commit()
        return urls

    def _flag(self, url: str, status: str, articles: int, err: str, inc_attempt=True):
        """
        Update issue status in database.
        
        Args:
            url: Issue URL
            status: New status ('done' or 'failed')
            articles: Number of articles found
            err: Error message if failed
            inc_attempt: Whether to increment attempt counter
        """
        self.con.execute("""
            UPDATE issue_status
            SET status=?,
                articles_found=?,
                error_message=?,
                attempt_count = attempt_count + ?,
                last_updated=CURRENT_TIMESTAMP
            WHERE issue_url=?""",
            (status, articles, err, 1 if inc_attempt else 0, url)
        )
        self.con.commit()

    def _build_session(self) -> requests.Session:
        """
        Create configured HTTP session.
        
        Returns:
            Configured requests.Session
        """
        s = requests.Session()
        s.headers.update(HEADERS)
        return s

    def _fetch_html(self, sess: requests.Session, url: str) -> Tuple[str, str]:
        """
        Fetch HTML content with retry logic.
        
        Args:
            sess: Requests session to use
            url: Target URL
            
        Returns:
            Tuple of (html_content, error_code)
        """
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                r = sess.get(url, timeout=TIMEOUT)
                r.raise_for_status()
                
                # Validate response
                if len(r.content) < 500:
                    return "", "TINY"
                if "search-verification" in r.url.lower() or "captcha" in r.text.lower():
                    return "", "CAPTCHA"
                    
                return r.text, ""
                
            except Exception as e:
                if attempt == MAX_RETRIES:
                    return "", "NET"
                time.sleep((2 ** attempt) + random.uniform(0.3, 1.0))

    def _parse_page(self, html: str, issue_url: str) -> List[Tuple]:
        """
        Extract article information from issue page HTML.
        
        Args:
            html: Raw HTML content
            issue_url: URL of the issue page
            
        Returns:
            List of article tuples (url, issue_url, id, title, authors, pdf_url)
        """
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("div.article-card,div.article-card-block,div.j-card")
        rows = []
        
        for c in cards:
            # Find article link
            a = c.select_one("a.article-title[href*='/issue/']")
            if not a:
                continue
                
            # Normalize article URL
            art_url = a["href"] if a["href"].startswith("http") \
                     else DERGIPARK_BASE + a["href"]
            
            # Extract article ID from URL
            art_id = art_url.rstrip("/").split("/")[-1]
            
            # Extract title
            title = a.get_text(" ", strip=True)
            
            # Extract authors
            auth = c.select_one("p.article-author")
            authors = auth.get_text(" ", strip=True) if auth else ""
            
            # Extract PDF link
            pdf_tag = c.select_one("a.article-download")
            pdf_url = ""
            if pdf_tag:
                h = pdf_tag.get("href", "")
                pdf_url = h if h.startswith("http") else DERGIPARK_BASE + h
            
            rows.append((art_url, issue_url, art_id, title, authors, pdf_url))
        
        return rows

    def _worker(self, issue_url: str):
        """
        Worker function to process a single issue.
        
        Args:
            issue_url: URL of issue to scrape
            
        Returns:
            Tuple of (status, url, rows) where status is 'OK' or 'FAIL:reason'
        """
        # Get or create thread-local session
        sess = getattr(self.local, "sess", None)
        if sess is None:
            sess = self._build_session()
            self.local.sess = sess

        # Fetch and parse
        html, err = self._fetch_html(sess, issue_url)
        if err:
            return ("FAIL", issue_url, err, [])

        rows = self._parse_page(html, issue_url)
        if not rows:
            return ("FAIL", issue_url, "EMPTY", [])
            
        return ("OK", issue_url, "", rows)

    def _progress_bar(self):
        """Display real-time progress statistics."""
        done_batch = self.ok + sum(self.fail.values())
        done_global = self.done_global_start + self.ok
        rate = done_batch / max((datetime.now() - self.start).total_seconds(), 0.1)
        eta = (self.total_issues - done_global) / rate if rate else 0
        fails = " ".join([f"{k}:{v}" for k, v in self.fail.items() if v])
        
        print(
            f"\r📊 {done_global}/{self.total_issues} "
            f"(batch {done_batch}/{self.batch_size}) "
            f"| ✅{self.ok} | ❌{fails or 0} | 📄{self.arts} "
            f"| ⚡{rate:>4.1f}/s | ETA {eta/60:>3.0f}m",
            end="", flush=True
        )

    def run(self):
        """Execute the complete article scraping pipeline."""
        self.start = datetime.now()

        print("📋 Initial database status:")
        self._print_db_status()

        round_no = 0
        while not self.stop:
            batch = self._claim_batch()
            if not batch:
                break
                
            round_no += 1
            self.batch_size = len(batch)
            print(f"\n🔄 ROUND {round_no} – {self.batch_size:,} issues")

            with ThreadPoolExecutor(max_workers=ARTICLE_SCRAPER_WORKERS) as pool:
                for status, url, err, rows in pool.map(self._worker, batch):
                    if status == "OK":
                        if rows:
                            self.con.executemany("""
                                INSERT OR IGNORE INTO articles
                                (article_url,issue_url,article_id,title,authors,pdf_url)
                                VALUES (?,?,?,?,?,?)""", 
                                rows
                            )
                        self._flag(url, 'done', len(rows), "", inc_attempt=False)
                        self.ok += 1
                        self.arts += len(rows)
                    else:
                        self._flag(url, 'failed', 0, err)
                        self.fail[err] += 1
                        
                    self._progress_bar()
                    time.sleep(DELAY_BETWEEN_REQUESTS / ARTICLE_SCRAPER_WORKERS)

            print("\n🔁 round finished")

        # Export results
        print("\n💾 Exporting results...")
        pd.read_sql_query("SELECT * FROM articles", self.con) \
            .to_csv(ARTICLES_CSV, index=False, encoding="utf-8-sig")
        pd.read_sql_query("SELECT * FROM issue_status WHERE status='failed'", self.con) \
            .to_csv(FAILED_ISSUES_CSV, index=False, encoding="utf-8-sig")
        
        print(f"💾 Saved: {ARTICLES_CSV.name}, {FAILED_ISSUES_CSV.name}")
        
        print("\n📋 Final database status:")
        self._print_db_status()
        
        print("\n🎉 ARTICLE SCRAPING COMPLETE")

    def _print_db_status(self):
        """Print summary of database status counts."""
        cur = self.con.execute("""
            SELECT status, COUNT(*) FROM issue_status GROUP BY status
        """)
        for status, count in cur.fetchall():
            print(f"   {status}: {count:,}")


def main():
    """CLI entry point."""
    Harvester().run()


if __name__ == "__main__":
    main()
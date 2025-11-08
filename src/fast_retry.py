#!/usr/bin/env python3
"""
DergiPark Fast Retry Script

Attempts multiple URL variations for failed issues to maximize recovery.
Uses aggressive retry strategies including language toggles, trailing slashes,
and different protocols.

Author: Alper Tunga Şahiner
"""

import random
import re
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

# Import configuration
sys.path.append(str(Path(__file__).parent.parent))
from config import (
    ARTICLES_DB, ARTICLES_CSV, FAILED_ISSUES_CSV,
    ARTICLE_SCRAPER_WORKERS, TIMEOUT, MAX_RETRIES, DERGIPARK_BASE
)

# Fast retry specific settings
HEAD_TIMEOUT = 1
HEARTBEAT_EVERY = 30


def conn():
    """
    Create database connection with WAL mode for performance.
    
    Returns:
        SQLite connection object
    """
    c = sqlite3.connect(ARTICLES_DB, check_same_thread=False)
    c.execute("pragma journal_mode=WAL")
    return c


def fails(c):
    """
    Get list of failed issue URLs from database.
    
    Args:
        c: Database connection
        
    Returns:
        List of failed issue URLs
    """
    return [r[0] for r in c.execute(
        "select issue_url from issue_status where status='failed'"
    )]


# Global session for HEAD requests
HEAD_S = requests.Session()


def head_ok(url):
    """
    Quick HEAD request to check if URL is accessible.
    
    Args:
        url: URL to check
        
    Returns:
        True if URL returns successful status code
    """
    try:
        return HEAD_S.head(url, timeout=HEAD_TIMEOUT, allow_redirects=True).status_code < 400
    except:
        return False


def get(url):
    """
    Fetch URL with validation.
    
    Args:
        url: URL to fetch
        
    Returns:
        HTML content string
        
    Raises:
        Various exceptions for different failure modes
    """
    r = requests.get(url, timeout=TIMEOUT, allow_redirects=True)
    r.raise_for_status()
    if len(r.content) < 500:
        raise ValueError("tiny")
    if "captcha" in r.text.lower():
        raise ValueError("captcha")
    return r.text


def vars(u):
    """
    Generate URL variations for retry attempts.
    
    Tries different combinations of:
    - Language segments (/en/ vs /tr/)
    - Trailing slashes
    - Query parameters
    - Protocol (http vs https)
    - www subdomain
    
    Args:
        u: Original URL
        
    Returns:
        List of unique URL variations
    """
    out = [u]
    
    # Apply transformations
    transformations = [
        # Toggle language
        lambda x: x.replace("/en/", "/tr/") if "/en/" in x else x.replace("/tr/", "/en/"),
        # Add/remove trailing slash
        lambda x: (x + "/") if not x.endswith("/") else x,
        # Add page parameter
        lambda x: (x + "?page=1") if "?page=" not in x else x,
        # Toggle https/http
        lambda x: x.replace("https://", "http://", 1) if x.startswith("https://") 
                 else x.replace("http://", "https://", 1),
        # Toggle www subdomain
        lambda x: x.replace("://", "://www.", 1) if "://www." not in x 
                 else x.replace("://www.", "://", 1)
    ]
    
    for fn in transformations:
        out.append(fn(u))
    
    # Deduplicate while preserving order
    seen, uniq = set(), []
    for v in out:
        if v not in seen:
            uniq.append(v)
            seen.add(v)
    
    return uniq


# Regex for extracting publication IDs
pid_re = re.compile(r'/issue/\d+/(\d+)')


def mk(h, issue, t, a=""):
    """
    Create article tuple from parsed data.
    
    Args:
        h: Article URL (href)
        issue: Issue URL
        t: Article title
        a: Authors string
        
    Returns:
        Tuple for database insertion
    """
    if not h.startswith("http"):
        h = DERGIPARK_BASE + h
    return (h, issue, h.rstrip("/").split("/")[-1], t, a, "")


def extract(html, issue):
    """
    Extract articles from HTML with multiple fallback strategies.
    
    Args:
        html: Page HTML content
        issue: Issue URL for reference
        
    Returns:
        Tuple of (article_rows, pdf_only_flag)
    """
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    
    # Strategy 1: Modern article cards
    for a in soup.select("div.article-card a.article-title"):
        author_elem = a.find_parent().select_one("p.article-author")
        authors = author_elem.get_text(" ", strip=True) if (author_elem and author_elem.name) else ""
        rows.append(mk(a['href'], issue, a.get_text(" ", strip=True), authors))
    
    # Strategy 2: Table-based layout
    if not rows:
        for tr in soup.select("table tr"):
            a = tr.select_one("a[href*='/issue/']")
            if a:
                rows.append(mk(a['href'], issue, a.get_text(" ", strip=True)))
    
    # Strategy 3: Any link containing issue pattern
    if not rows:
        for a in soup.find_all("a", href=lambda h: h and '/issue/' in h):
            if pid_re.search(a['href']):
                title = a.get_text(" ", strip=True) or a['href']
                rows.append(mk(a['href'], issue, title))
    
    # Check if it's a PDF-only issue
    pdf_only = bool(soup.select_one("a[href*='download/issue-file']")) and not rows
    
    return rows, pdf_only


def worker(issue):
    """
    Worker function to retry a failed issue with all URL variations.
    
    Args:
        issue: Issue URL to retry
        
    Returns:
        Tuple of (status, url, rows)
    """
    err = "NET"
    
    # Try each URL variation
    for v in vars(issue):
        if not head_ok(v):
            continue
            
        try:
            html = get(v)
            rows, pdf_only = extract(html, issue)
            
            if rows or pdf_only:
                return ("OK", issue, rows)
                
        except Exception as e:
            err = str(e)
    
    return ("FAIL:" + err, issue, [])


def main():
    """Execute fast retry on all failed issues."""
    c = conn()
    todo = fails(c)
    total = len(todo)
    
    if not total:
        print("✅ No failures left to retry.")
        sys.exit()

    print(f"⚡ Fast retry on {total} failed issues")
    print(f"⚙️  Using {ARTICLE_SCRAPER_WORKERS} workers")
    
    ok = fail = radd = 0
    start = datetime.now()
    next_beat = start

    with ThreadPoolExecutor(max_workers=ARTICLE_SCRAPER_WORKERS) as pool:
        futures = [pool.submit(worker, u) for u in todo]
        
        for fut in as_completed(futures):
            stat, u, rows = fut.result()
            
            if stat == "OK":
                # Success - insert articles and mark done
                if rows:
                    c.executemany(
                        "insert or ignore into articles values (?,?,?,?,?,?)",
                        rows
                    )
                c.execute(
                    "update issue_status set status='done',articles_found=?,error_message='' "
                    "where issue_url=?",
                    (len(rows), u)
                )
                ok += 1
                radd += len(rows)
                print(f"   ✅ {u} (+{len(rows)})")
                
            else:
                # Failed - update error message
                reason = stat.split(':', 1)[1]
                c.execute(
                    "update issue_status set error_message=?, attempt_count=attempt_count+1 "
                    "where issue_url=?",
                    (reason, u)
                )
                fail += 1
                print(f"   ❌ {u} → {reason}")
            
            # Progress display
            done = ok + fail
            rate = done / max((datetime.now() - start).total_seconds(), 0.1)
            eta = (total - done) / rate if rate else 0
            print(
                f"\r📊 {done}/{total} | ✅{ok} | ❌{fail} | 📄+{radd} | "
                f"⚡{rate:4.1f}/s | ETA {eta/60:3.0f}m",
                end="", flush=True
            )
            
            # Heartbeat
            if (datetime.now() - next_beat).total_seconds() > HEARTBEAT_EVERY:
                print("\n   …still working")
                next_beat = datetime.now()

    # Commit and export
    c.commit()
    pd.read_sql_query("select * from articles", c).to_csv(
        ARTICLES_CSV, index=False, encoding='utf-8-sig'
    )
    pd.read_sql_query("select * from issue_status where status='failed'", c).to_csv(
        FAILED_ISSUES_CSV, index=False, encoding='utf-8-sig'
    )
    
    print(f"\n\n✅ Fast retry completed")
    print(f"   Recovered: {ok}")
    print(f"   Still failed: {fail}")


if __name__ == "__main__":
    main()
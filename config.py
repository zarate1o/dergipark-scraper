"""
Configuration file for DergiPark Scraper
Modify these settings according to your environment
"""
from pathlib import Path

# ════════════════════════════════════════════════════════════════════════════
#                              PATHS CONFIGURATION
# ════════════════════════════════════════════════════════════════════════════

# Base directory - MODIFY THIS to your preferred location
BASE_DIR = Path(__file__).parent / "data"

# Ensure base directory exists
BASE_DIR.mkdir(parents=True, exist_ok=True)

# Output files
JOURNAL_JSON = BASE_DIR / "dergipark_journals.json"
JOURNAL_CSV = BASE_DIR / "complete_journal_list_from_oai.csv"
PUBLISHER_JSON = BASE_DIR / "journal_publishers.json"
ISSUES_CSV = BASE_DIR / "all_issues.csv"
ARTICLES_CSV = BASE_DIR / "all_articles.csv"
FAILED_JOURNALS_CSV = BASE_DIR / "failed_journals.csv"
FAILED_ISSUES_CSV = BASE_DIR / "failed_issues.csv"
SUCCESS_JOURNALS_CSV = BASE_DIR / "successful_journals.csv"

# Database files
SCRAPER_DB = BASE_DIR / "scraper_state.db"
ARTICLES_DB = BASE_DIR / "stage2_articles.db"

# ════════════════════════════════════════════════════════════════════════════
#                           SCRAPING CONFIGURATION
# ════════════════════════════════════════════════════════════════════════════

# Performance settings
MAX_WORKERS = 12                    # Number of parallel threads
TIMEOUT = 45                        # Request timeout in seconds
MAX_RETRIES = 5                     # Maximum HTTP retry attempts
DELAY_BETWEEN_REQUESTS = 1.5        # Delay between requests (seconds)

# Stage-specific settings
JOURNAL_EXPLORER_WORKERS = 4        # Conservative for first stage
ARCHIVE_SCRAPER_WORKERS = 12        # More aggressive for archive scraping
ARTICLE_SCRAPER_WORKERS = 16        # Most aggressive for article scraping

# Retry logic
MAX_ROUNDS = 3                      # Full passes over failed items
STUCK_MINUTES = 15                  # Reset in_progress items after this time

# Batch processing
BATCH_LIMIT = 10_000               # Maximum items per batch

# ════════════════════════════════════════════════════════════════════════════
#                              HTTP CONFIGURATION
# ════════════════════════════════════════════════════════════════════════════

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,tr;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
}

# ════════════════════════════════════════════════════════════════════════════
#                            DERGIPARK URLs
# ════════════════════════════════════════════════════════════════════════════

DERGIPARK_BASE = "https://dergipark.org.tr"
JOURNAL_EXPLORE_URL = f"{DERGIPARK_BASE}/tr/pub/explore/journals"
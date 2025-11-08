# Detailed Usage Guide

This guide provides detailed instructions for running and customizing the DergiPark scraper.

## Table of Contents

1. [First-Time Setup](#first-time-setup)
2. [Running Individual Stages](#running-individual-stages)
3. [Resuming Interrupted Runs](#resuming-interrupted-runs)
4. [Performance Tuning](#performance-tuning)
5. [Output Files Explained](#output-files-explained)
6. [Common Workflows](#common-workflows)
7. [Advanced Usage](#advanced-usage)

## First-Time Setup

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Output Directory

Edit `config.py` and set `BASE_DIR`:
```python
# Change this to your preferred location
BASE_DIR = Path("/path/to/your/output/directory")
```

### 3. Test Configuration
```bash
# Quick test - scrape just 10 journals
python src/journal_explorer.py
# Should complete in < 1 minute
```

## Running Individual Stages

### Stage 1: Journal Discovery
```bash
python src/journal_explorer.py
```

**What it does**: Discovers all journals by paginating through DergiPark's journal listing.

**When to run**: First step of any scraping operation.

**Output files**:
- `complete_journal_list_from_oai.csv` - Main output for next stage
- `dergipark_journals.json` - Full metadata backup
- `journal_publishers.json` - Publisher information

**Runtime**: ~5-10 minutes

### Stage 2: Archive Scraping
```bash
python src/archive_scraper.py
```

**What it does**: Visits each journal's archive page and extracts issue information.

**Requirements**: Must have `complete_journal_list_from_oai.csv` from Stage 1.

**Output files**:
- `all_issues.csv` - Main output for next stage
- `successful_journals.csv` - Journals that were scraped successfully
- `failed_journals.csv` - Journals that encountered errors
- `scraper_state.db` - State database (for resumability)

**Runtime**: ~2-4 hours for full dataset

**Progress indicator**:
```
📊 1245/3000 | ✅ 980 (78.7%) | ❌ 45 | 🚫 220 | 📄 45,230 | ⚡3.2/j | ETA  45m
```

Meaning:
- `1245/3000`: Processed 1245 out of 3000 journals
- `✅ 980`: 980 successful (78.7% success rate)
- `❌ 45`: 45 failed
- `🚫 220`: 220 had no issues
- `📄 45,230`: Total issues found
- `⚡3.2/j`: Average 3.2 issues per journal
- `ETA 45m`: Estimated 45 minutes remaining

### Stage 3: Article Scraping
```bash
python src/article_scraper.py
```

**What it does**: Extracts article metadata from each issue page.

**Requirements**: Must have `all_issues.csv` from Stage 2.

**Output files**:
- `all_articles.csv` - Raw article data
- `failed_issues.csv` - Issues that couldn't be scraped
- `stage2_articles.db` - State database

**Runtime**: ~4-8 hours for full dataset

### Stage 4: Fast Retry
```bash
python src/fast_retry.py
```

**What it does**: Attempts URL variations for failed issues.

**When to run**: After Stage 3, to recover failed issues.

**Runtime**: ~30-60 minutes

### Stage 5: Data Cleaning
```bash
# Full cleaning pipeline
python src/data_cleaner.py

# Or clean for Stata only
python src/data_cleaner.py --stata-only --input data/all_articles.csv --output data/stata_ready.csv

# Or deduplicate only
python src/data_cleaner.py --dedupe-only --input data/stata_ready.csv --output data/final.csv
```

## Resuming Interrupted Runs

All stages are resumable! If you interrupt (Ctrl+C) or the script crashes:

**Stage 2 & 3 are fully resumable:**
```bash
# Just run the same command again
python src/archive_scraper.py  # Continues from where it stopped
python src/article_scraper.py  # Continues from where it stopped
```

The SQLite databases (`scraper_state.db`, `stage2_articles.db`) track progress and prevent re-scraping completed items.

**To start fresh:**
```bash
# Delete the state databases
rm data/scraper_state.db
rm data/stage2_articles.db

# Then run again
python src/archive_scraper.py
```

## Performance Tuning

### For Faster Scraping
```python
# In config.py
MAX_WORKERS = 20              # Increase parallelism
DELAY_BETWEEN_REQUESTS = 0.8  # Decrease delay (be careful!)
```

**Warning**: Too aggressive settings may trigger rate limiting or CAPTCHAs.

### For More Stable Scraping
```python
# In config.py
MAX_WORKERS = 4               # Fewer concurrent connections
DELAY_BETWEEN_REQUESTS = 2.5  # Longer delays
MAX_RETRIES = 8               # More retry attempts
```

### For Low-Memory Systems
```python
# In config.py
BATCH_LIMIT = 5_000           # Smaller batches
MAX_WORKERS = 6               # Fewer threads
```

## Output Files Explained

### CSV Files

| File | Contents | Stage | Use |
|------|----------|-------|-----|
| `complete_journal_list_from_oai.csv` | Journal list | 1 | Input for Stage 2 |
| `all_issues.csv` | Issue list | 2 | Input for Stage 3 |
| `all_articles.csv` | Raw articles | 3 | Needs cleaning |
| `all_articles_stata.csv` | Stata-compatible | 5 | Statistical analysis |
| `all_articles_final.csv` | Clean, deduplicated | 5 | **Use this for analysis** |
| `failed_journals.csv` | Failed journals | 2 | Review errors |
| `failed_issues.csv` | Failed issues | 3 | Review errors |

### Database Files

| File | Purpose | Can Delete? |
|------|---------|-------------|
| `scraper_state.db` | Stage 2 progress | After Stage 2 complete |
| `stage2_articles.db` | Stage 3 progress | After Stage 5 complete |

### JSON Files

| File | Contents |
|------|----------|
| `dergipark_journals.json` | Full journal metadata with timestamps |
| `journal_publishers.json` | Journal-to-publisher mappings |

## Common Workflows

### Workflow 1: First-Time Complete Scrape
```bash
# Takes ~6-12 hours total
python examples/full_pipeline_example.py
```

### Workflow 2: Update Existing Dataset
```bash
# 1. Re-discover journals (picks up new ones)
python src/journal_explorer.py

# 2. Scrape only new/changed journals
# The scraper will skip already-completed journals
python src/archive_scraper.py
python src/article_scraper.py

# 3. Clean the updated data
python src/data_cleaner.py
```

### Workflow 3: Recover From Failed Run
```bash
# If Stage 2 was interrupted
python src/archive_scraper.py  # Resumes automatically

# If Stage 3 was interrupted
python src/article_scraper.py  # Resumes automatically

# Then retry failures
python src/fast_retry.py

# Finally clean
python src/data_cleaner.py
```

### Workflow 4: Scrape Specific Journals Only
```bash
# 1. Edit complete_journal_list_from_oai.csv - keep only journals you want
# 2. Delete scraper_state.db
rm data/scraper_state.db

# 3. Run Stage 2-5 normally
python src/archive_scraper.py
python src/article_scraper.py
python src/fast_retry.py
python src/data_cleaner.py
```

## Advanced Usage

### Custom Data Processing
```python
# In your own script
from src.data_cleaner import deduplicate_and_normalize
import pandas as pd

# Load and process
df = pd.read_csv("data/all_articles.csv")

# Your custom processing here
df = df[df['title'].str.contains('machine learning', case=False)]

# Then clean
from src.data_cleaner import deduplicate_and_normalize
clean_df = deduplicate_and_normalize(input_csv="filtered_articles.csv")
```

### Monitoring Long Runs
```bash
# Run in background and log output
nohup python src/archive_scraper.py > scrape.log 2>&1 &

# Monitor progress
tail -f scrape.log

# Check if still running
ps aux | grep archive_scraper
```

### Extracting Specific Fields
```python
import pandas as pd

# Load final data
df = pd.read_csv("data/all_articles_final.csv")

# Extract just what you need
authors_df = df[['article_id', 'title', 'authors', 'pdf_url']]
authors_df.to_csv("authors_only.csv", index=False)
```

## Troubleshooting

### "CAPTCHA detected" errors

**Problem**: Too many requests triggered anti-bot measures.

**Solution**:
```python
# In config.py - make scraping more polite
MAX_WORKERS = 4
DELAY_BETWEEN_REQUESTS = 3.0
```

Then wait a few hours and try again.

### Many failed journals/issues

**Problem**: Network issues, temporary server problems, or URL changes.

**Solution**:
1. Check `failed_journals.csv` or `failed_issues.csv` for error messages
2. Run fast_retry.py - recovers many failures
3. If still failing, wait and retry later (server may be down)

### "Database is locked"

**Problem**: Multiple instances trying to access same database.

**Solution**:
1. Make sure only one scraper is running at a time
2. Kill any hung processes: `pkill -f archive_scraper`
3. If persists, restart and reduce MAX_WORKERS

### Memory errors

**Problem**: Processing too much data at once.

**Solution**:
```python
# In config.py
BATCH_LIMIT = 3_000  # Smaller batches
MAX_WORKERS = 4      # Fewer parallel operations
```

## Tips for Success

1. **Start small**: Test with a small run first before full scrape
2. **Monitor resources**: Watch CPU/memory/network during runs
3. **Save intermediate results**: Don't delete CSVs until final stage complete
4. **Be patient**: Full scrape takes hours - let it run overnight
5. **Check errors**: Review failed_*.csv files to understand issues
6. **Backup databases**: Copy .db files before experimenting

## Getting Help

If you encounter issues:

1. Check this guide first
2. Review error messages in failed_*.csv files
3. Look at console output for clues
4. Try reducing workers/increasing delays
5. Check if DergiPark site is accessible

---

*Last updated: 2025*
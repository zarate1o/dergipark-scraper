# DergiPark Scraper

A robust, production-ready web scraper for collecting comprehensive metadata from [DergiPark](https://dergipark.org.tr), Turkey's largest academic journal platform. This project extracts journal, issue, and article metadata at scale, with built-in resilience, resumability, and data quality controls.

## 🎯 Project Overview

DergiPark hosts thousands of Turkish academic journals across all disciplines. This scraper systematically collects:

- **Journal metadata**: Names, IDs, publishers, archive URLs
- **Issue information**: Volume numbers, publication dates, issue URLs  
- **Article details**: Titles, authors, article IDs, PDF links

The scraper was originally developed to create a comprehensive dataset of Turkish academic publications for research on scholarly communication patterns, but can be adapted for various applications including bibliometric analysis, research trend monitoring, and institutional repository building.

## ✨ Key Features

- **Multi-stage pipeline**: Modular design with clear separation of concerns
- **Fault tolerance**: Automatic retry logic with exponential backoff
- **Resumability**: SQLite-based state tracking allows interruption and continuation
- **Parallel processing**: Configurable thread pools for optimal performance
- **Data quality**: Built-in cleaning, deduplication, and normalization
- **Graceful shutdown**: Preserves progress on interruption (Ctrl+C)
- **Comprehensive logging**: Real-time progress tracking and statistics

## 📋 Requirements

- Python 3.8+
- Dependencies listed in `requirements.txt`

## 🚀 Quick Start

### Installation
```bash
# Clone the repository
git clone https://github.com/zarate1o/dergipark-scraper.git
cd dergipark-scraper

# Install dependencies
pip install -r requirements.txt
```

### Configuration

Edit `config.py` to customize:
- Output directory paths
- Number of parallel workers
- Request timeouts and retry limits
- Delay between requests

**Important**: Modify `BASE_DIR` in `config.py` to set your preferred output location.

### Running the Complete Pipeline
```bash
# Run the full pipeline (all stages)
python examples/full_pipeline_example.py

# Or run individual stages
python examples/full_pipeline_example.py --stage journals
python examples/full_pipeline_example.py --stage archives
python examples/full_pipeline_example.py --stage articles
python examples/full_pipeline_example.py --stage retry
python examples/full_pipeline_example.py --stage clean
```

## 📚 Pipeline Stages

### Stage 1: Journal Discovery
```bash
python src/journal_explorer.py
```

Discovers all journals on DergiPark by paginating through the journal listing pages.

**Output**: 
- `complete_journal_list_from_oai.csv` - List of all journals with IDs and URLs
- `dergipark_journals.json` - Full journal metadata including publishers

**Typical runtime**: 1-2 minutes

### Stage 2: Archive Scraping
```bash
python src/archive_scraper.py
```

Visits each journal's archive page to discover all published issues.

**Input**: `complete_journal_list_from_oai.csv`  
**Output**: 
- `all_issues.csv` - Complete list of issues with volume/date information
- `scraper_state.db` - SQLite database for resumability

**Typical runtime**: 8-10 minutes (for ~3000 journals)

### Stage 3: Article Scraping
```bash
python src/article_scraper.py
```

Extracts article metadata from each issue page.

**Input**: `all_issues.csv`  
**Output**:
- `all_articles.csv` - Raw article data including titles, authors, PDFs
- `stage2_articles.db` - SQLite database for resumability

**Typical runtime**: 4-8 hours (for ~50,000+ issues)

### Stage 4: Fast Retry
```bash
python src/fast_retry.py
```

Attempts multiple URL variations for previously failed issues to maximize data recovery.

**Input**: Failed issues from `stage2_articles.db`  
**Output**: Updated `all_articles.csv` with recovered data

**Typical runtime**: 30-60 minutes

### Stage 5: Data Cleaning
```bash
python src/data_cleaner.py
```

Cleans and normalizes the final dataset.

**Operations**:
- Removes line breaks and tabs from text fields
- Deduplicates articles by article ID
- Normalizes URLs to consistent format
- Exports Stata-compatible CSV

**Output**: `all_articles_final.csv` - Clean, analysis-ready dataset

## 🏗️ Project Structure
```
dergipark-scraper/
├── README.md                  # This file
├── requirements.txt           # Python dependencies
├── config.py                  # Configuration settings
├── src/
│   ├── __init__.py
│   ├── journal_explorer.py   # Stage 1: Journal discovery
│   ├── archive_scraper.py    # Stage 2: Issue scraping
│   ├── article_scraper.py    # Stage 3: Article extraction
│   ├── fast_retry.py          # Stage 4: Failed issue retry
│   └── data_cleaner.py        # Stage 5: Data cleaning
├── examples/
│   └── full_pipeline_example.py  # Complete pipeline runner
├── docs/
│   └── USAGE.md               # Detailed usage guide
└── data/                      # Output directory (created automatically)
    ├── *.csv                  # Output CSV files
    ├── *.json                 # JSON metadata
    └── *.db                   # SQLite state databases
```

## ⚙️ Configuration Options

Key settings in `config.py`:
```python
# Performance tuning
MAX_WORKERS = 12              # Parallel threads (adjust based on your CPU/network)
TIMEOUT = 45                  # Request timeout in seconds
MAX_RETRIES = 5               # HTTP retry attempts
DELAY_BETWEEN_REQUESTS = 1.5  # Polite crawling delay

# Retry logic
MAX_ROUNDS = 3                # Full retry passes for failed items
STUCK_MINUTES = 15            # Reset hung processes after this time
```

## 📊 Expected Output

After running the complete pipeline, you'll have:

- **~3,000 journals** catalogued
- **~50,000+ issues** discovered  
- **~1,000,000+ articles** with metadata

Actual numbers vary as DergiPark continuously adds new content.

## 🔧 Technical Details

### Resilience Features

- **Exponential backoff**: Retries with increasing delays to handle rate limits
- **CAPTCHA detection**: Identifies and reports verification pages
- **Redirect handling**: Tracks journal URL changes
- **Session pooling**: Reuses connections for efficiency
- **State persistence**: SQLite databases preserve progress across runs

### Data Quality

- **Deduplication**: Removes duplicate articles based on article IDs
- **URL normalization**: Ensures consistent URL formatting
- **Text cleaning**: Removes problematic characters for statistical software
- **Validation**: Checks for minimum response sizes and content validity

### Politeness

- Configurable delays between requests
- Respects server responses (429, 503)
- Thread-limited concurrent requests
- User-agent identification

## 🐛 Troubleshooting

**Issue**: Script stops with "CAPTCHA detected"
- **Solution**: Decrease `MAX_WORKERS` and increase `DELAY_BETWEEN_REQUESTS` in `config.py`

**Issue**: Many failures in Stage 2/3
- **Solution**: Run Stage 4 (fast_retry.py) which tries multiple URL variations

**Issue**: Database locked errors
- **Solution**: Reduce `MAX_WORKERS` or ensure no other processes are accessing the database

**Issue**: Out of memory errors
- **Solution**: Reduce `BATCH_LIMIT` in `config.py` or process in smaller chunks

## 📝 Use Cases

This scraper can been used for:

- **Bibliometric analysis**: Studying publication patterns in Turkish academia
- **Research trend analysis**: Tracking emerging topics and collaboration networks
- **Institutional assessment**: Evaluating university research output
- **Data journalism**: Investigating academic publishing in Turkey
- **Digital humanities**: Creating corpora for text analysis

## 🤝 Contributing

This is a research tool developed for academic purposes. Contributions, bug reports, and suggestions are welcome.

## ⚖️ Legal & Ethical Considerations

- This scraper is for **research and educational purposes**
- Respects `robots.txt` and implements polite crawling practices
- Does not bypass paywalls or access restrictions
- Only collects publicly available metadata
- Users are responsible for compliance with DergiPark's terms of service

## 📧 Contact

**Author**: Alper Tunga Şahiner  
**Purpose**: Academic research on Turkish scholarly publishing

## 🔗 Related Projects

- [DergiPark Official Site](https://dergipark.org.tr)


## 📜 License

MIT License - See LICENSE file for details

## 🙏 Acknowledgments

Built using:
- `requests` for HTTP operations
- `BeautifulSoup` for HTML parsing  
- `pandas` for data manipulation
- `SQLite` for state management


---

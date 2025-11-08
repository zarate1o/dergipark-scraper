#!/usr/bin/env python3
"""
Complete DergiPark Scraping Pipeline Example

Demonstrates how to run the full scraping pipeline from start to finish.
This example shows the typical workflow for scraping DergiPark data.

Author: Alper Tunga Şahiner
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from journal_explorer import DergiParkExplorer
from archive_scraper import DergiParkScraper
from article_scraper import Harvester
from fast_retry import main as fast_retry
from data_cleaner import full_cleaning_pipeline


def run_complete_pipeline():
    """
    Execute the complete DergiPark scraping pipeline.
    
    Pipeline stages:
    1. Journal Discovery - Find all journals on DergiPark
    2. Archive Scraping - Discover all issues for each journal
    3. Article Scraping - Extract article metadata from each issue
    4. Fast Retry - Retry failed issues with URL variations
    5. Data Cleaning - Clean and normalize final dataset
    """
    
    print("""
╔════════════════════════════════════════════════════════════════╗
║                                                                ║
║           DERGIPARK COMPLETE SCRAPING PIPELINE                 ║
║                                                                ║
║  This will scrape all journals, issues, and articles from     ║
║  DergiPark. The process may take several hours depending      ║
║  on your connection and the number of workers configured.     ║
║                                                                ║
╚════════════════════════════════════════════════════════════════╝
    """)
    
    response = input("Do you want to continue? (yes/no): ")
    if response.lower() not in ['yes', 'y']:
        print("Pipeline cancelled.")
        return
    
    # Stage 1: Journal Discovery
    print("\n" + "=" * 70)
    print("STAGE 1: JOURNAL DISCOVERY")
    print("=" * 70)
    print("Discovering all journals on DergiPark...")
    
    explorer = DergiParkExplorer()
    explorer.run()
    
    print(f"\n✅ Stage 1 complete: {len(explorer.journals)} journals discovered")
    
    # Stage 2: Archive Scraping
    print("\n" + "=" * 70)
    print("STAGE 2: ARCHIVE SCRAPING")
    print("=" * 70)
    print("Scraping issue information from journal archives...")
    
    scraper = DergiParkScraper()
    scraper.run()
    
    print(f"\n✅ Stage 2 complete: {scraper.stats['total_issues']} issues discovered")
    
    # Stage 3: Article Scraping
    print("\n" + "=" * 70)
    print("STAGE 3: ARTICLE SCRAPING")
    print("=" * 70)
    print("Extracting article metadata from issue pages...")
    
    harvester = Harvester()
    harvester.run()
    
    print(f"\n✅ Stage 3 complete: {harvester.arts} articles scraped")
    
    # Stage 4: Fast Retry (optional but recommended)
    print("\n" + "=" * 70)
    print("STAGE 4: FAST RETRY")
    print("=" * 70)
    print("Retrying failed issues with URL variations...")
    
    fast_retry()
    
    print("\n✅ Stage 4 complete: Fast retry finished")
    
    # Stage 5: Data Cleaning
    print("\n" + "=" * 70)
    print("STAGE 5: DATA CLEANING")
    print("=" * 70)
    print("Cleaning and normalizing final dataset...")
    
    final_df = full_cleaning_pipeline()
    
    print(f"\n✅ Stage 5 complete: {len(final_df)} clean articles")
    
    # Final summary
    print("\n" + "=" * 70)
    print("PIPELINE COMPLETE!")
    print("=" * 70)
    print(f"""
Summary:
  - Journals discovered: {len(explorer.journals)}
  - Issues found: {scraper.stats['total_issues']}
  - Articles scraped: {len(final_df)}
  
Output files created:
  - dergipark_journals.json
  - complete_journal_list_from_oai.csv
  - all_issues.csv
  - all_articles.csv
  - all_articles_final.csv
  
Check the data/ directory for all output files.
    """)


def run_single_stage(stage: str):
    """
    Run a single stage of the pipeline.
    
    Args:
        stage: Stage name ('journals', 'archives', 'articles', 'retry', or 'clean')
    """
    stages = {
        'journals': lambda: DergiParkExplorer().run(),
        'archives': lambda: DergiParkScraper().run(),
        'articles': lambda: Harvester().run(),
        'retry': fast_retry,
        'clean': lambda: full_cleaning_pipeline(),
    }
    
    if stage not in stages:
        print(f"Unknown stage: {stage}")
        print(f"Available stages: {', '.join(stages.keys())}")
        return
    
    print(f"\nRunning stage: {stage}")
    stages[stage]()
    print(f"\n✅ Stage '{stage}' complete")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(
        description="DergiPark scraping pipeline"
    )
    parser.add_argument(
        "--stage",
        choices=['journals', 'archives', 'articles', 'retry', 'clean'],
        help="Run only a specific stage"
    )
    
    args = parser.parse_args()
    
    if args.stage:
        run_single_stage(args.stage)
    else:
        run_complete_pipeline()
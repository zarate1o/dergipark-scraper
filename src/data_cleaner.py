#!/usr/bin/env python3
"""
DergiPark Data Cleaner

Cleans and normalizes scraped article data for analysis and export.
Handles line breaks, deduplication, and URL normalization.

Author: Alper Tunga Şahiner
"""

import sys
from pathlib import Path

import pandas as pd

# Import configuration
sys.path.append(str(Path(__file__).parent.parent))
from config import ARTICLES_CSV, BASE_DIR


def clean_articles_for_stata(
    input_csv: Path = ARTICLES_CSV,
    output_csv: Path = None
) -> pd.DataFrame:
    """
    Clean article data for Stata compatibility.
    
    Removes problematic line breaks and tabs that can cause issues
    when importing into Stata or other statistical software.
    
    Args:
        input_csv: Path to raw articles CSV
        output_csv: Path for cleaned output (default: all_articles_stata.csv)
        
    Returns:
        Cleaned DataFrame
    """
    if output_csv is None:
        output_csv = BASE_DIR / "all_articles_stata.csv"
    
    print(f"📖 Reading: {input_csv}")
    df = pd.read_csv(input_csv)
    
    # Collapse hard line-breaks and tabs inside text fields
    for col in ["title", "authors"]:
        if col in df.columns:
            df[col] = (
                df[col]
                .astype(str)
                .str.replace(r"[\r\n\t]+", " ", regex=True)  # CR/LF/TAB → space
                .str.split()
                .str.join(" ")  # Collapse multiple spaces
            )
    
    # Export with Unix LF line endings and UTF-8-SIG BOM for Excel compatibility
    df.to_csv(output_csv, index=False, encoding="utf-8-sig", lineterminator="\n")
    
    print(f"✅ Stata-compatible file saved: {output_csv}")
    print(f"   Rows: {len(df):,}")
    
    return df


def deduplicate_and_normalize(
    input_csv: Path = None,
    output_csv: Path = None
) -> pd.DataFrame:
    """
    Deduplicate articles and normalize URLs.
    
    Performs:
    1. Removes duplicate articles (same article_id)
    2. Normalizes language segments in URLs to Turkish (/tr/)
    3. Ensures consistent URL formatting
    
    Args:
        input_csv: Path to input CSV (default: all_articles_stata.csv)
        output_csv: Path for cleaned output (default: all_articles_clean.csv)
        
    Returns:
        Deduplicated and normalized DataFrame
    """
    if input_csv is None:
        input_csv = BASE_DIR / "all_articles_stata.csv"
    if output_csv is None:
        output_csv = BASE_DIR / "all_articles_clean.csv"
    
    print(f"📖 Reading: {input_csv}")
    df = pd.read_csv(input_csv)
    
    before = len(df)
    
    # 1. Drop duplicate articles (keep first occurrence)
    if "article_id" in df.columns:
        df = df.drop_duplicates(subset="article_id", keep="first")
        after = len(df)
        print(f"🗑️  Removed {before - after:,} duplicate articles")
    
    # 2. Normalize language segment in URLs to Turkish
    url_columns = ["article_url", "issue_url", "pdf_url"]
    for col in url_columns:
        if col in df.columns:
            df[col] = (
                df[col]
                .astype(str)
                .str.replace("/en/", "/tr/", regex=False)
            )
    
    print("🔄 Normalized all URLs to Turkish language segment (/tr/)")
    
    # 3. Export final clean dataset
    df.to_csv(
        output_csv,
        index=False,
        encoding="utf-8-sig",
        lineterminator="\n"
    )
    
    print(f"✅ Clean dataset saved: {output_csv}")
    print(f"   Final row count: {len(df):,}")
    
    return df


def full_cleaning_pipeline(
    raw_csv: Path = ARTICLES_CSV,
    final_csv: Path = None
) -> pd.DataFrame:
    """
    Execute complete cleaning pipeline.
    
    Combines both cleaning steps into a single operation:
    1. Clean for Stata compatibility
    2. Deduplicate and normalize
    
    Args:
        raw_csv: Path to raw articles CSV from scraper
        final_csv: Path for final clean output
        
    Returns:
        Final cleaned DataFrame
    """
    if final_csv is None:
        final_csv = BASE_DIR / "all_articles_final.csv"
    
    print("\n" + "=" * 60)
    print("DERGIPARK DATA CLEANING PIPELINE")
    print("=" * 60 + "\n")
    
    # Step 1: Clean for Stata
    print("STEP 1: Cleaning for Stata compatibility...")
    stata_csv = BASE_DIR / "all_articles_stata.csv"
    df = clean_articles_for_stata(raw_csv, stata_csv)
    
    print("\n" + "-" * 60 + "\n")
    
    # Step 2: Deduplicate and normalize
    print("STEP 2: Deduplicating and normalizing...")
    df = deduplicate_and_normalize(stata_csv, final_csv)
    
    print("\n" + "=" * 60)
    print("✅ CLEANING COMPLETE")
    print("=" * 60)
    print(f"\nFinal clean dataset: {final_csv}")
    print(f"Total articles: {len(df):,}")
    
    return df


def main():
    """CLI entry point - runs full cleaning pipeline."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Clean and normalize DergiPark article data"
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=ARTICLES_CSV,
        help="Input CSV file (default: all_articles.csv)"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=BASE_DIR / "all_articles_final.csv",
        help="Output CSV file (default: all_articles_final.csv)"
    )
    parser.add_argument(
        "--stata-only",
        action="store_true",
        help="Only perform Stata cleaning (no deduplication)"
    )
    parser.add_argument(
        "--dedupe-only",
        action="store_true",
        help="Only perform deduplication (assumes Stata cleaning done)"
    )
    
    args = parser.parse_args()
    
    if args.stata_only:
        clean_articles_for_stata(args.input, args.output)
    elif args.dedupe_only:
        deduplicate_and_normalize(args.input, args.output)
    else:
        full_cleaning_pipeline(args.input, args.output)


if __name__ == "__main__":
    main()
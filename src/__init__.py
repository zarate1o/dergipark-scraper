"""
DergiPark Scraper - A robust scraper for DergiPark academic journal metadata

This package provides tools to scrape Turkish academic journals from DergiPark,
including journal metadata, issue information, and article details.
"""

__version__ = "1.0.0"
__author__ = "Alper Tunga Şahiner"
__license__ = "MIT"

from .journal_explorer import DergiParkExplorer
from .archive_scraper import DergiParkScraper
from .article_scraper import Harvester
from .data_cleaner import clean_articles_for_stata, deduplicate_and_normalize

__all__ = [
    "DergiParkExplorer",
    "DergiParkScraper",
    "Harvester",
    "clean_articles_for_stata",
    "deduplicate_and_normalize",
]
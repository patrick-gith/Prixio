from .api_engine import APIEngine
from .arxiv_engine import ArXivEngine
from .base import BaseEngine, CrawlResult
from .crawlee_engine import CrawleeEngine
from .crawl4ai_engine import Crawl4AIEngine
from .db_engine import DBEngine
from .embedded_engine import EmbeddedEngine
from .file_engine import FileEngine
from .github_engine import GitHubEngine
from .mobile_app_engine import MobileAppEngine
from .rss_engine import RSSEngine
from .scrapy_engine import ScrapyEngine
from .stackoverflow_engine import StackOverflowEngine
from .stealth_engine import StealthEngine
from .websearch_engine import WebSearchEngine
from .linkedin_engine import LinkedInEngine
from .twitter_engine import TwitterEngine
from .medium_engine import MediumEngine

from .youtube_engine import YouTubeEngine
from .reddit_engine import RedditEngine
from .wikipedia_engine import WikipediaEngine

ENGINES = {
    "crawlee": CrawleeEngine,
    "scrapy": ScrapyEngine,
    "crawl4ai": Crawl4AIEngine,
    "stealth": StealthEngine,
    "api": APIEngine,
    "db": DBEngine,
    "file": FileEngine,
    "mobile_app": MobileAppEngine,
    "github": GitHubEngine,
    "arxiv": ArXivEngine,
    "websearch": WebSearchEngine,
    # P3 nouveaux
    "rss": RSSEngine,
    "wikipedia": WikipediaEngine,
    "stackoverflow": StackOverflowEngine,
    "embedded": EmbeddedEngine,
    "youtube": YouTubeEngine,
    "reddit": RedditEngine,
    "linkedin": LinkedInEngine,
    "twitter": TwitterEngine,
    "medium": MediumEngine,
}


def get_engine(name):
    cls = ENGINES.get(name)
    if cls is None:
        raise ValueError(f"Moteur inconnu : {name}")
    return cls()

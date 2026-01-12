import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


# Reddit JSON API parameters
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Reddit Scraper 1.0"
}
REQUEST_DELAY = 2  # Seconds between requests to avoid rate limiting

# Category definitions with time filters for "top"
CATEGORIES = {
    "top_alltime": ("top", "all"),
    "top_year": ("top", "year"),
    "top_month": ("top", "month"),
    "top_week": ("top", "week"),
    "new": ("new", None),
    "best": ("best", None),
    "hot": ("hot", None),
    "rising": ("rising", None),
}


def get_json_url(subreddit: str, category: str, time_filter: str | None = None, after: str | None = None, limit: int = 100) -> str:
    """Build Reddit JSON API URL for a subreddit category.
    
    Args:
        subreddit: Name of the subreddit
        category: One of 'top', 'new', 'best', 'hot', 'rising'
        time_filter: For 'top' category: 'hour', 'day', 'week', 'month', 'year', 'all'
        after: Pagination token (fullname of the last post)
        limit: Number of posts per request (max 100)
    """
    url = f"https://www.reddit.com/r/{subreddit}/{category}.json?limit={limit}&raw_json=1"
    if after:
        url += f"&after={after}"
    if time_filter and category == "top":
        url += f"&t={time_filter}"
    return url


def extract_post_data(post: dict, source: str) -> dict:
    """Extract relevant fields from a Reddit post object.
    
    Args:
        post: Raw post data from Reddit API
        source: Source category (e.g., 'top_alltime', 'new', 'best')
        
    Returns:
        Dictionary with cleaned post data
    """
    data = post.get("data", {})
    
    # Convert Unix timestamp to ISO format (timezone-aware UTC)
    created_utc = data.get("created_utc", 0)
    created_datetime = datetime.fromtimestamp(created_utc, timezone.utc).isoformat() if created_utc else None
    
    return {
        "id": data.get("id"),
        "title": data.get("title"),
        "selftext": data.get("selftext", ""),
        "author": data.get("author"),
        "subreddit": data.get("subreddit"),
        "created_datetime": created_datetime,
        "num_comments": data.get("num_comments", 0),
        "score": data.get("score", 0),  # Net upvotes (upvotes - downvotes)
        "upvote_ratio": data.get("upvote_ratio", 0),  # Ratio of upvotes to total votes
        "link_flair_text": data.get("link_flair_text"),
        "url": data.get("url"),
        "permalink": f"https://www.reddit.com{data.get('permalink', '')}",
        "is_self": data.get("is_self", False),
        "over_18": data.get("over_18", False),
        "source": source,
    }


def fetch_posts(subreddit: str, source: str, after: str | None = None) -> tuple[list[dict], str | None]:
    """Fetch a page of posts from a subreddit.
    
    Args:
        subreddit: Name of the subreddit
        source: Source key (e.g., 'top_alltime', 'new', 'best')
        after: Pagination token
        
    Returns:
        Tuple of (list of posts, next pagination token)
    """
    category, time_filter = CATEGORIES[source]
    url = get_json_url(subreddit, category, time_filter, after)
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=30)
        response.raise_for_status()
        data = response.json()
        
        children = data.get("data", {}).get("children", [])
        next_after = data.get("data", {}).get("after")
        
        posts = [extract_post_data(post, source) for post in children]
        return posts, next_after
        
    except requests.exceptions.RequestException as e:
        print(f"  Error fetching {source}: {e}")
        return [], None
    except json.JSONDecodeError as e:
        print(f"  Error parsing JSON for {source}: {e}")
        return [], None


def scrape_category(subreddit: str, source: str, seen_ids: set, max_posts: int = 1000) -> list[dict]:
    """Scrape all posts from a category until no new posts or limit reached.
    
    Args:
        subreddit: Name of the subreddit
        source: Source key (e.g., 'top_alltime', 'new', 'best')
        seen_ids: Set of already seen post IDs (for deduplication)
        max_posts: Maximum posts to fetch from this category
        
    Returns:
        List of new (deduplicated) posts
    """
    print(f"\nScraping r/{subreddit}/{source}...")
    
    all_posts = []
    after = None
    consecutive_no_new = 0
    max_consecutive_no_new = 3  # Stop after 3 pages with no new posts
    
    while len(all_posts) < max_posts:
        posts, next_after = fetch_posts(subreddit, source, after)
        
        if not posts:
            print(f"  No more posts returned")
            break
        
        # Deduplicate against seen_ids
        new_posts = [p for p in posts if p["id"] not in seen_ids]
        
        if not new_posts:
            consecutive_no_new += 1
            print(f"  Page returned {len(posts)} posts, 0 new (attempt {consecutive_no_new}/{max_consecutive_no_new})")
            if consecutive_no_new >= max_consecutive_no_new:
                print(f"  Stopping: {max_consecutive_no_new} consecutive pages with no new posts")
                break
        else:
            consecutive_no_new = 0
            all_posts.extend(new_posts)
            for p in new_posts:
                seen_ids.add(p["id"])
            print(f"  Fetched {len(posts)} posts, {len(new_posts)} new. Total new: {len(all_posts)}")
        
        # Check if there are more pages
        if not next_after:
            print(f"  Reached end of {source}")
            break
            
        after = next_after
        time.sleep(REQUEST_DELAY)  # Rate limiting
    
    return all_posts


def save_to_jsonl(posts: list[dict], filepath: Path) -> None:
    """Save posts to a JSONL file.
    
    Args:
        posts: List of post dictionaries
        filepath: Output file path
    """
    with open(filepath, "w", encoding="utf-8") as f:
        for post in posts:
            f.write(json.dumps(post, ensure_ascii=False) + "\n")
    print(f"\nSaved {len(posts)} posts to {filepath}")


def load_existing_ids(filepath: Path) -> set:
    """Load existing post IDs from a JSONL file.
    
    Args:
        filepath: Path to existing JSONL file
        
    Returns:
        Set of post IDs
    """
    ids = set()
    if filepath.exists():
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    post = json.loads(line.strip())
                    if "id" in post:
                        ids.add(post["id"])
                except json.JSONDecodeError:
                    continue
    return ids


def scrape_subreddit(
    subreddit: str,
    sources: list[str] | None = None,
    max_posts_per_source: int = 1000,
    output_dir: str = "output"
) -> list[dict]:
    """Scrape posts from a subreddit across multiple sources.
    
    Args:
        subreddit: Name of the subreddit
        sources: List of sources to scrape (default: top_alltime, top_year, top_month, top_week, new, best)
        max_posts_per_source: Maximum posts per source
        output_dir: Directory to save output files
        
    Returns:
        List of all scraped posts
    """
    if sources is None:
        sources = ["top_alltime", "top_year", "top_month", "top_week", "new", "best"]
    
    # Create output directory
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    # Output file
    output_file = output_path / f"{subreddit}_posts.jsonl"
    
    # Load existing IDs to avoid duplicates across runs
    seen_ids = load_existing_ids(output_file)
    initial_count = len(seen_ids)
    if initial_count > 0:
        print(f"Loaded {initial_count} existing post IDs from {output_file}")
    
    all_posts = []
    
    for source in sources:
        posts = scrape_category(subreddit, source, seen_ids, max_posts_per_source)
        all_posts.extend(posts)
        print(f"  {source}: {len(posts)} new posts")
    
    # Sort by creation time (newest first)
    all_posts.sort(key=lambda x: x.get("created_datetime", ""), reverse=True)
    
    # Load existing posts and merge
    existing_posts = []
    if output_file.exists():
        with open(output_file, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    existing_posts.append(json.loads(line.strip()))
                except json.JSONDecodeError:
                    continue
    
    # Combine and deduplicate
    combined = {p["id"]: p for p in existing_posts}
    for p in all_posts:
        combined[p["id"]] = p  # Update with new data
    
    final_posts = sorted(combined.values(), key=lambda x: x.get("created_datetime", ""), reverse=True)
    
    # Save
    save_to_jsonl(final_posts, output_file)
    
    print(f"\n{'='*50}")
    print(f"Summary for r/{subreddit}:")
    print(f"  New posts scraped: {len(all_posts)}")
    print(f"  Total posts saved: {len(final_posts)}")
    print(f"  Output file: {output_file}")
    print(f"{'='*50}")
    
    return all_posts


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Scrape Reddit posts from a subreddit",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Available sources:
  top_alltime  - Top posts of all time
  top_year     - Top posts from past year
  top_month    - Top posts from past month
  top_week     - Top posts from past week
  new          - Newest posts
  best         - Best posts
  hot          - Hot posts
  rising       - Rising posts

Examples:
  python main.py LocalLLaMA
  python main.py r/LocalLLaMA --max-posts 500
  python main.py machinelearning --sources top_alltime new best
        """
    )
    parser.add_argument(
        "subreddit",
        type=str,
        help="Name of the subreddit (e.g., 'LocalLLaMA' or 'r/LocalLLaMA')"
    )
    parser.add_argument(
        "--max-posts",
        type=int,
        default=1000,
        help="Maximum posts to fetch per source (default: 1000)"
    )
    parser.add_argument(
        "--sources",
        nargs="+",
        choices=list(CATEGORIES.keys()),
        default=["top_alltime", "top_year", "top_month", "top_week", "new", "best"],
        help="Sources to scrape (default: top_alltime top_year top_month top_week new best)"
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="output",
        help="Output directory (default: output)"
    )
    return parser.parse_args()


def main():
    args = parse_args()
    
    # Clean subreddit name (remove 'r/' prefix if present)
    subreddit = args.subreddit
    if subreddit.startswith("r/"):
        subreddit = subreddit[2:]
    
    print(f"Reddit Scraper")
    print(f"{'='*50}")
    print(f"Subreddit: r/{subreddit}")
    print(f"Sources: {', '.join(args.sources)}")
    print(f"Max posts per source: {args.max_posts}")
    
    scrape_subreddit(
        subreddit=subreddit,
        sources=args.sources,
        max_posts_per_source=args.max_posts,
        output_dir=args.output_dir
    )


if __name__ == "__main__":
    main()

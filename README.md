# Reddit Scraper

Scrapes text posts from a subreddit and saves them to JSONL format.

## Usage

```bash
python main.py <subreddit> [options]
```

**Examples:**
```bash
python main.py LocalLLaMA
python main.py r/machinelearning --max-posts 500
python main.py python --sources top_alltime new
```

**Options:**
- `--max-posts` - Max posts per source (default: 1000)
- `--sources` - Sources to scrape: `top_alltime`, `top_year`, `top_month`, `top_week`, `new`, `best`, `hot`, `rising`
- `--output-dir` - Output directory (default: `output/`)

## Output

Posts are saved to `output/<subreddit>_posts.jsonl` with fields: id, title, selftext, author, created_datetime, num_comments, score, upvote_ratio, link_flair_text, url, permalink, is_self, over_18, source.

## Limitations

- Reddit's API limits results to ~1000 posts per category
- Only scrapes text content (selftext) — does not download images, videos, or linked media
- Deduplicates across sources and runs

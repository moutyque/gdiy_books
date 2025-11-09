"""
Spotify Episodes Book Recommendations Extractor with Aggregation
Fetches numbered episodes, extracts books from HTML (Title - Author format), and aggregates.
"""
import os
import sys
import re
import json
from typing import List, Dict, Optional
from collections import defaultdict
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv


def display_aggregated_books(aggregated: Dict[str, Dict]) -> None:
    """
    Display aggregated book recommendations as Markdown table sorted by count.
    """
    # Sort by count (descending), then by title
    sorted_books = sorted(
        aggregated.items(),
        key=lambda x: (-x[1]['count'], x[1]['title'])
    )

    print(f"\n{'=' * 100}")
    print(f"ALL RECOMMENDED BOOKS")
    print(f"{'=' * 100}")
    print(f"Total Unique Books: {len(sorted_books)}")
    print(f"Total Recommendations: {sum(b['count'] for _, b in sorted_books)}")
    print(f"{'=' * 100}\n")

    # Print as Markdown table
    print("| Name | Author | Read |")
    print("|------|--------|------|")

    for normalized, book in sorted_books:
        # Escape pipe characters in title/author to avoid breaking table
        title = book['title'].replace('|', '\\|')
        author = book['author'].replace('|', '\\|')

        print(f"| {title} | {author} | |")

    print(f"\n{'=' * 100}")

    # Show top 10 with episode details
    print(f"\nTOP 10 MOST RECOMMENDED BOOKS (detailed view):\n")

    for idx, (normalized, book) in enumerate(sorted_books[:10], 1):
        print(f"{idx}. **{book['title']}** by {book['author']}")
        print(f"   Recommended **{book['count']}** time(s)")

        if book['urls']:
            print(f"   URLs: {', '.join(book['urls'][:2])}")

        print(f"   Episodes (showing first 5):")
        for ep in book['episodes'][:5]:
            print(f"     • {ep['title']} ({ep['date']})")

        if len(book['episodes']) > 5:
            print(f"     ... and {len(book['episodes']) - 5} more episodes")

        print()

    print(f"{'=' * 100}\n")


def save_markdown_table(aggregated: Dict[str, Dict], filename: str = "books_table.md") -> None:
    """
    Save aggregated books as a standalone Markdown table file.
    """
    sorted_books = sorted(
        aggregated.items(),
        key=lambda x: (-x[1]['count'], x[1]['title'])
    )

    with open(filename, 'w', encoding='utf-8') as f:
        f.write("# Recommended Books\n\n")
        f.write(f"**Total Unique Books:** {len(sorted_books)}  \n")
        f.write(f"**Total Recommendations:** {sum(b['count'] for _, b in sorted_books)}  \n\n")

        f.write("| Name | Author | Read |\n")
        f.write("|------|--------|------|\n")

        for normalized, book in sorted_books:
            title = book['title'].replace('|', '\\|')
            author = book['author'].replace('|', '\\|')
            f.write(f"| {title} | {author} |  |\n")

        # Add detailed section
        f.write("\n---\n\n")
        f.write("## Top 10 Most Recommended Books\n\n")

        for idx, (normalized, book) in enumerate(sorted_books[:10], 1):
            f.write(f"### {idx}. {book['title']}\n\n")
            f.write(f"**Author:** {book['author']}  \n")
            f.write(f"**Recommended:** {book['count']} time(s)  \n\n")

            if book['urls']:
                f.write(f"**Links:**\n")
                for url in book['urls'][:3]:
                    f.write(f"- {url}\n")
                f.write("\n")

            f.write(f"**Featured in Episodes:**\n")
            for ep in book['episodes'][:5]:
                f.write(f"- {ep['title']} ({ep['date']})\n")

            if len(book['episodes']) > 5:
                f.write(f"- *...and {len(book['episodes']) - 5} more episodes*\n")

            f.write("\n")

    print(f"✓ Saved Markdown table to {filename}", file=sys.stderr)


def extract_episode_id(input_str: str) -> str:
    """Extract episode ID from Spotify URL or return input if already an ID."""
    pattern = r'episode/([a-zA-Z0-9]+)'
    match = re.search(pattern, input_str)
    if match:
        return match.group(1)
    return input_str.strip()


def get_access_token(client_id: str, client_secret: str) -> str:
    """Authenticate with Spotify API using Client Credentials flow."""
    auth_url = "https://accounts.spotify.com/api/token"
    response = requests.post(
        auth_url,
        auth=(client_id, client_secret),
        data={"grant_type": "client_credentials"},
        timeout=10
    )

    if response.status_code != 200:
        raise Exception(f"Authentication failed: {response.status_code} - {response.text}")

    data = response.json()
    return data["access_token"]


def get_show_id_from_episode(episode_id: str, access_token: str) -> tuple:
    """Fetch episode metadata and extract the show ID."""
    api_url = f"https://api.spotify.com/v1/episodes/{episode_id}"
    headers = {"Authorization": f"Bearer {access_token}"}

    response = requests.get(api_url, headers=headers, timeout=10)

    if response.status_code == 404:
        raise Exception(f"Episode not found: {episode_id}")
    elif response.status_code == 429:
        retry_after = response.headers.get("Retry-After", "unknown")
        raise Exception(f"Rate limit exceeded. Retry after {retry_after} seconds")
    elif response.status_code != 200:
        raise Exception(f"API error: {response.status_code} - {response.text}")

    episode_data = response.json()
    return episode_data["show"]["id"], episode_data["show"]["name"]


def get_all_episodes_with_descriptions(show_id: str, access_token: str) -> List[Dict]:
    """
    Fetch ALL episodes from a show with full HTML descriptions.
    Returns list of episode dictionaries including 'html_description'.
    """
    episodes = []
    limit = 50
    offset = 0
    headers = {"Authorization": f"Bearer {access_token}"}

    print(f"Fetching episodes with descriptions...", file=sys.stderr)

    while True:
        api_url = f"https://api.spotify.com/v1/shows/{show_id}/episodes"
        params = {
            "limit": limit,
            "offset": offset,
            "market": "US"
        }

        response = requests.get(api_url, headers=headers, params=params, timeout=10)

        if response.status_code == 404:
            raise Exception(f"Show not found: {show_id}")
        elif response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "unknown")
            raise Exception(f"Rate limit exceeded. Retry after {retry_after} seconds")
        elif response.status_code != 200:
            raise Exception(f"API error: {response.status_code} - {response.text}")

        data = response.json()

        for item in data["items"]:
            episodes.append({
                "id": item["id"],
                "name": item["name"],
                "release_date": item["release_date"],
                "duration_ms": item["duration_ms"],
                "description": item.get("description", ""),
                "html_description": item.get("html_description", "")
            })

        if data["next"] is None:
            break

        offset += limit
        print(f"  Fetched {len(episodes)} episodes so far...", file=sys.stderr)

    return episodes


def filter_numbered_episodes(episodes: List[Dict]) -> List[Dict]:
    """Filter episodes to keep only those where title STARTS with '#'."""
    return [ep for ep in episodes if ep["name"].startswith("#")]


def normalize_book_title(title: str) -> str:
    """
    Normalize book title for comparison.
    Removes extra whitespace, converts to lowercase, removes special chars.
    """
    # Convert to lowercase
    normalized = title.lower()

    # Remove common punctuation at start/end
    normalized = normalized.strip('.,;:!?()[]{}"\'-')

    # Normalize whitespace
    normalized = ' '.join(normalized.split())

    # Remove common articles at start (for better matching)
    for article in ['the ', 'a ', 'an ', 'le ', 'la ', 'les ', 'un ', 'une ']:
        if normalized.startswith(article):
            normalized = normalized[len(article):]
            break

    return normalized


def parse_title_author(text: str) -> tuple:
    """
    Parse "Title - Author" format from link text.

    Args:
        text: Full text from <a> tag, expected format "Title - Author"

    Returns:
        Tuple of (title, author). If no separator found, returns (text, "Unknown")

    Examples:
        "Sapiens - Yuval Noah Harari" -> ("Sapiens", "Yuval Noah Harari")
        "Thinking, Fast and Slow - Daniel Kahneman" -> ("Thinking, Fast and Slow", "Daniel Kahneman")
        "Just a Title" -> ("Just a Title", "Unknown")
        "Title - Author - Extra" -> ("Title", "Author - Extra")
    """
    text = text.strip()

    # Look for " - " separator (space-dash-space)
    # Split only on first occurrence to handle titles with dashes
    parts = text.split(' - ', 1)

    if len(parts) == 2:
        title = parts[0].strip()
        author = parts[1].strip()
        return title, author

    # No separator found, treat entire text as title
    return text, "Unknown"


def extract_book_recommendations_html(html_description: str) -> Optional[List[Dict]]:
    """
    Extract book recommendations from HTML description.

    Looks for section "Les recommandations de lecture :" and parses <a> tags in lists.
    Each link text is expected in format "Title - Author".

    Returns:
        List of dicts with 'book', 'author', and 'url' keys, or None if not found.
    """
    if not html_description:
        return None

    soup = BeautifulSoup(html_description, 'html.parser')

    # Find the recommendations heading
    heading = None
    for tag in soup.find_all(['h2', 'h3', 'h4', 'p', 'strong', 'b']):
        if 'recommandations de lecture' in tag.get_text().lower():
            heading = tag
            break

    if not heading:
        return None

    books = []

    # Find next <ul> or <ol> after heading
    next_list = heading.find_next(['ul', 'ol'])
    list_items = []

    if next_list:
        list_items = next_list.find_all('li')
    else:
        # Look for <li> tags in subsequent siblings
        for sibling in heading.find_next_siblings():
            if sibling.name in ['h1', 'h2', 'h3', 'h4']:
                break
            if sibling.name in ['ul', 'ol']:
                list_items.extend(sibling.find_all('li'))
            elif sibling.name == 'li':
                list_items.append(sibling)

    # Extract books from list items
    for li in list_items:
        links = li.find_all('a', href=True)

        for link in links:
            full_text = link.get_text().strip()
            book_url = link['href']

            # Skip empty or very short text
            if len(full_text) < 3:
                continue

            # Parse "Title - Author" format
            title, author = parse_title_author(full_text)

            # Skip if title is too short after parsing
            if len(title) < 2:
                continue

            books.append({
                "book": title,
                "author": author,
                "url": book_url
            })

    return books if books else None


def process_episodes_for_books(episodes: List[Dict]) -> List[Dict]:
    """
    Process all episodes and extract book recommendations from HTML.

    Returns:
        List of dicts with episode metadata + books list.
    """
    results = []

    print(f"\nExtracting book recommendations from {len(episodes)} episodes...", file=sys.stderr)

    for idx, episode in enumerate(episodes, 1):
        if idx % 10 == 0:
            print(f"  Processed {idx}/{len(episodes)} episodes...", file=sys.stderr)

        books = extract_book_recommendations_html(episode["html_description"])

        results.append({
            "episode_id": episode["id"],
            "episode_title": episode["name"],
            "release_date": episode["release_date"],
            "books": books if books else [],
            "has_recommendations": books is not None
        })

    return results


def aggregate_books(results: List[Dict]) -> Dict[str, Dict]:
    """
    Aggregate all books across episodes with recommendation counts.

    Returns:
        Dict mapping normalized_title -> {
            'title': original_title,
            'author': author,
            'count': recommendation_count,
            'urls': list of unique URLs,
            'episodes': list of episode titles
        }
    """
    aggregated = defaultdict(lambda: {
        'title': '',
        'author': '',
        'count': 0,
        'urls': set(),
        'episodes': []
    })

    for result in results:
        for book in result['books']:
            normalized = normalize_book_title(book['book'])

            entry = aggregated[normalized]

            # Keep the first/most common title and author seen
            if not entry['title']:
                entry['title'] = book['book']
                entry['author'] = book['author']

            entry['count'] += 1

            if book['url']:
                entry['urls'].add(book['url'])

            entry['episodes'].append({
                'title': result['episode_title'],
                'date': result['release_date']
            })

    # Convert sets to lists for JSON serialization
    for entry in aggregated.values():
        entry['urls'] = list(entry['urls'])

    return dict(aggregated)


def save_to_json(show_name: str, results: List[Dict], aggregated: Dict[str, Dict],
                 filename: str = "book_recommendations.json") -> None:
    """Save extracted book recommendations and aggregation to JSON file."""
    output = {
        "show_name": show_name,
        "total_episodes": len(results),
        "episodes_with_books": sum(1 for r in results if r["has_recommendations"]),
        "total_books": sum(len(r["books"]) for r in results),
        "unique_books": len(aggregated),
        "episodes": results,
        "aggregated_books": [
            {
                "title": book['title'],
                "author": book['author'],
                "recommendation_count": book['count'],
                "urls": book['urls'],
                "episodes": book['episodes']
            }
            for normalized, book in sorted(
                aggregated.items(),
                key=lambda x: (-x[1]['count'], x[1]['title'])
            )
        ]
    }

    with open(filename, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"✓ Saved to {filename}", file=sys.stderr)


def display_summary(results: List[Dict]) -> None:
    """Display summary statistics."""
    episodes_with_books = sum(1 for r in results if r["has_recommendations"])
    total_books = sum(len(r["books"]) for r in results)

    print(f"\n{'='*80}")
    print(f"EXTRACTION SUMMARY")
    print(f"{'='*80}")
    print(f"Total Episodes Processed: {len(results)}")
    print(f"Episodes with Book Recommendations: {episodes_with_books}")
    print(f"Total Books Found: {total_books}")
    print(f"{'='*80}\n")


def main():
    """CLI entry point."""
    load_dotenv()
    client_id = os.getenv("SPOTIFY_CLIENT_ID")
    client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")

    if not client_id or not client_secret:
        print("ERROR: Missing Spotify API credentials", file=sys.stderr)
        print("\nSetup instructions:", file=sys.stderr)
        print("1. Create app at https://developer.spotify.com/dashboard", file=sys.stderr)
        print("2. Create .env file with:", file=sys.stderr)
        print("   SPOTIFY_CLIENT_ID=your_client_id", file=sys.stderr)
        print("   SPOTIFY_CLIENT_SECRET=your_client_secret", file=sys.stderr)
        sys.exit(1)

    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <episode_url_or_id> [--output filename.json] [--markdown filename.md]",
              file=sys.stderr)
        print(f"\nExamples:", file=sys.stderr)
        print(f"  {sys.argv[0]} https://open.spotify.com/episode/4gaCJVR2tBtdQT5aJh9bDI", file=sys.stderr)
        print(f"  {sys.argv[0]} 4gaCJVR2tBtdQT5aJh9bDI --output books.json --markdown books.md", file=sys.stderr)
        sys.exit(1)

    episode_input = sys.argv[1]

    # Parse output filenames
    output_file = "book_recommendations.json"
    markdown_file = "books_table.md"

    if "--output" in sys.argv:
        try:
            idx = sys.argv.index("--output")
            output_file = sys.argv[idx + 1]
        except (IndexError, ValueError):
            print("ERROR: --output requires a filename", file=sys.stderr)
            sys.exit(1)

    if "--markdown" in sys.argv:
        try:
            idx = sys.argv.index("--markdown")
            markdown_file = sys.argv[idx + 1]
        except (IndexError, ValueError):
            print("ERROR: --markdown requires a filename", file=sys.stderr)
            sys.exit(1)

    try:
        episode_id = extract_episode_id(episode_input)
        print(f"Looking up episode: {episode_id}...", file=sys.stderr)

        access_token = get_access_token(client_id, client_secret)

        show_id, show_name = get_show_id_from_episode(episode_id, access_token)
        print(f"Found show: {show_name}", file=sys.stderr)
        print(f"Show ID: {show_id}", file=sys.stderr)

        # Fetch all episodes with descriptions
        all_episodes = get_all_episodes_with_descriptions(show_id, access_token)

        # Filter to numbered episodes
        print(f"Filtering for episodes starting with '#'...", file=sys.stderr)
        numbered_episodes = filter_numbered_episodes(all_episodes)
        print(f"Found {len(numbered_episodes)} numbered episodes", file=sys.stderr)

        # Extract book recommendations
        results = process_episodes_for_books(numbered_episodes)

        # Display summary
        display_summary(results)

        # Aggregate books across all episodes
        print("Aggregating book recommendations...", file=sys.stderr)
        aggregated = aggregate_books(results)

        # Display aggregated books as Markdown table
        display_aggregated_books(aggregated)

        # Save to JSON
        save_to_json(show_name, results, aggregated, output_file)

        # Save Markdown table
        save_markdown_table(aggregated, markdown_file)

    except requests.RequestException as e:
        print(f"ERROR: Network error - {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

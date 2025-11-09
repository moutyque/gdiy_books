"""
Spotify Episodes Book Recommendations Extractor (HTML Parser)
Fetches numbered episodes and extracts book links from HTML descriptions.
"""
import os
import sys
import re
import json
from typing import List, Dict, Optional
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv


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


def extract_book_recommendations_html(html_description: str) -> Optional[List[Dict]]:
    """
    Extract book recommendations from HTML description.

    Looks for section "Les recommandations de lecture :" and parses <a> tags in lists.

    Returns:
        List of dicts with 'book', 'author', and 'url' keys, or None if not found.
    """
    if not html_description:
        return None

    soup = BeautifulSoup(html_description, 'html.parser')

    # Find the recommendations heading
    # Look for text containing "Les recommandations de lecture"
    heading = None
    for tag in soup.find_all(['h2', 'h3', 'h4', 'p', 'strong', 'b']):
        if 'recommandations de lecture' in tag.get_text().lower():
            heading = tag
            break

    if not heading:
        return None

    books = []

    # Find all content after the heading until next major heading or end
    current = heading.next_sibling

    # Collect all list items after the heading
    list_items = []

    # Strategy 1: Find next <ul> or <ol> after heading
    next_list = heading.find_next(['ul', 'ol'])
    if next_list:
        list_items = next_list.find_all('li')
    else:
        # Strategy 2: Look for <li> tags in subsequent siblings
        for sibling in heading.find_next_siblings():
            if sibling.name in ['h1', 'h2', 'h3', 'h4']:
                # Stop at next heading
                break
            if sibling.name in ['ul', 'ol']:
                list_items.extend(sibling.find_all('li'))
            elif sibling.name == 'li':
                list_items.append(sibling)

    # Extract books from list items
    for li in list_items:
        # Find all <a> tags in this list item
        links = li.find_all('a', href=True)

        for link in links:
            book_title = link.get_text().strip()
            book_url = link['href']

            # Skip empty or very short titles
            if len(book_title) < 3:
                continue

            # Try to find author in surrounding text
            author = "Unknown"

            # Get all text from the <li>, then try to extract author
            full_text = li.get_text()

            # Common patterns for author after book title:
            # "Book Title by Author"
            # "Book Title - Author"
            # "Book Title, Author"
            # "Book Title (Author)"

            # Remove the book title from full text to get remainder
            remaining_text = full_text.replace(book_title, '', 1).strip()

            # Try to extract author from remaining text
            author_patterns = [
                r'^by\s+(.+?)(?:\s*[,;.]|$)',
                r'^-\s+(.+?)(?:\s*[,;.]|$)',
                r'^,\s+(.+?)(?:\s*[,;.]|$)',
                r'^\(\s*(.+?)\s*\)',
                r'^de\s+(.+?)(?:\s*[,;.]|$)',
                r'^par\s+(.+?)(?:\s*[,;.]|$)',
            ]

            for pattern in author_patterns:
                match = re.match(pattern, remaining_text, re.IGNORECASE)
                if match:
                    author = match.group(1).strip()
                    break

            # Clean up author name
            author = author.strip('.,;()[]')

            books.append({
                "book": book_title,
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


def save_to_json(show_name: str, results: List[Dict], filename: str = "book_recommendations.json") -> None:
    """Save extracted book recommendations to JSON file."""
    output = {
        "show_name": show_name,
        "total_episodes": len(results),
        "episodes_with_books": sum(1 for r in results if r["has_recommendations"]),
        "total_books": sum(len(r["books"]) for r in results),
        "episodes": results
    }

    with open(filename, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n✓ Saved to {filename}", file=sys.stderr)


def display_summary(results: List[Dict]) -> None:
    """Display summary statistics."""
    episodes_with_books = sum(1 for r in results if r["has_recommendations"])
    total_books = sum(len(r["books"]) for r in results)

    print(f"\n{'='*80}")
    print(f"BOOK RECOMMENDATIONS SUMMARY")
    print(f"{'='*80}")
    print(f"Total Episodes Processed: {len(results)}")
    print(f"Episodes with Book Recommendations: {episodes_with_books}")
    print(f"Total Books Found: {total_books}")
    print(f"{'='*80}\n")

    # Show sample
    print("Sample Episodes with Books:\n")
    count = 0
    for result in results:
        if result["has_recommendations"] and count < 3:
            print(f"📚 {result['episode_title']}")
            print(f"   Date: {result['release_date']}")
            print(f"   Books ({len(result['books'])}):")
            for book in result["books"][:5]:  # Show first 5
                print(f"     • {book['book']} by {book['author']}")
                if book['url']:
                    print(f"       🔗 {book['url'][:60]}...")
            if len(result["books"]) > 5:
                print(f"     ... and {len(result['books']) - 5} more")
            print()
            count += 1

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
        print(f"Usage: {sys.argv[0]} <episode_url_or_id> [--output filename.json]", file=sys.stderr)
        print(f"\nExamples:", file=sys.stderr)
        print(f"  {sys.argv[0]} https://open.spotify.com/episode/4gaCJVR2tBtdQT5aJh9bDI", file=sys.stderr)
        print(f"  {sys.argv[0]} 4gaCJVR2tBtdQT5aJh9bDI --output my_books.json", file=sys.stderr)
        sys.exit(1)

    episode_input = sys.argv[1]

    # Parse output filename
    output_file = "book_recommendations.json"
    if "--output" in sys.argv:
        try:
            idx = sys.argv.index("--output")
            output_file = sys.argv[idx + 1]
        except (IndexError, ValueError):
            print("ERROR: --output requires a filename", file=sys.stderr)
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

        # Save to JSON
        save_to_json(show_name, results, output_file)

    except requests.RequestException as e:
        print(f"ERROR: Network error - {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

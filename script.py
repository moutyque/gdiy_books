"""
Spotify Numbered Episodes Fetcher
Fetches and displays only episodes where title STARTS with "#".
"""
import os
import sys
import re
from typing import List, Dict
import requests
from dotenv import load_dotenv


def extract_episode_id(input_str: str) -> str:
    """
    Extract episode ID from Spotify URL or return input if already an ID.

    Examples:
        https://open.spotify.com/episode/4gaCJVR2tBtdQT5aJh9bDI -> 4gaCJVR2tBtdQT5aJh9bDI
        4gaCJVR2tBtdQT5aJh9bDI -> 4gaCJVR2tBtdQT5aJh9bDI
    """
    pattern = r'episode/([a-zA-Z0-9]+)'
    match = re.search(pattern, input_str)
    if match:
        return match.group(1)
    return input_str.strip()


def get_access_token(client_id: str, client_secret: str) -> str:
    """
    Authenticate with Spotify API using Client Credentials flow.
    Returns access token or raises exception on failure.
    """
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


def get_show_id_from_episode(episode_id: str, access_token: str) -> str:
    """
    Fetch episode metadata and extract the show ID.
    """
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


def get_all_episodes(show_id: str, access_token: str) -> List[Dict]:
    """
    Fetch ALL episodes from a show using pagination.
    Returns list of episode dictionaries with 'name' and 'release_date'.
    """
    episodes = []
    limit = 50  # Max per page
    offset = 0
    headers = {"Authorization": f"Bearer {access_token}"}

    print(f"Fetching episodes (this may take a moment for large shows)...", file=sys.stderr)

    while True:
        api_url = f"https://api.spotify.com/v1/shows/{show_id}/episodes"
        params = {
            "limit": limit,
            "offset": offset,
            "market": "US"  # Optional: can be removed or parameterized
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

        # Extract episode info
        for item in data["items"]:
            episodes.append({
                "name": item["name"],
                "release_date": item["release_date"],
                "duration_ms": item["duration_ms"],
                "id": item["id"]
            })

        # Check if more pages exist
        if data["next"] is None:
            break

        offset += limit
        print(f"  Fetched {len(episodes)} episodes so far...", file=sys.stderr)

    return episodes


def filter_numbered_episodes(episodes: List[Dict]) -> List[Dict]:
    """
    Filter episodes to keep only those where title STARTS with "#".

    Examples that match:
        "#2089 - Guest Name"
        "#1 - First Episode"
        "#1000"

    Examples that DON'T match:
        "Special Episode #100"
        "Bonus: #1234 Clip"
        "Interview #500 - Guest"
    """
    return [ep for ep in episodes if ep["name"].startswith("#")]


def display_episodes(show_name: str, episodes: List[Dict], total_episodes: int) -> None:
    """Pretty-print filtered episode titles."""
    print(f"\n{'='*100}")
    print(f"SHOW: {show_name}")
    print(f"{'='*100}")
    print(f"Total Episodes: {total_episodes}")
    print(f"Numbered Episodes (starting with '#'): {len(episodes)}\n")

    # Sort by release date (newest first)
    episodes_sorted = sorted(episodes, key=lambda x: x["release_date"], reverse=True)

    print(f"{'#':<6} {'Release Date':<15} {'Title':<75}")
    print(f"{'-'*100}")

    for idx, episode in enumerate(episodes_sorted, 1):
        title = episode["name"]
        # Truncate long titles
        if len(title) > 72:
            title = title[:69] + "..."

        print(f"{idx:<6} {episode['release_date']:<15} {title:<75}")

    print(f"{'='*100}\n")


def export_to_file(show_name: str, episodes: List[Dict], total_episodes: int, filename: str = "numbered_episodes.txt") -> None:
    """Export filtered episode titles to a text file."""
    episodes_sorted = sorted(episodes, key=lambda x: x["release_date"], reverse=True)

    with open(filename, "w", encoding="utf-8") as f:
        f.write(f"Show: {show_name}\n")
        f.write(f"Total Episodes: {total_episodes}\n")
        f.write(f"Numbered Episodes (starting with '#'): {len(episodes)}\n")
        f.write(f"{'='*100}\n\n")

        for idx, episode in enumerate(episodes_sorted, 1):
            f.write(f"{idx}. [{episode['release_date']}] {episode['name']}\n")

    print(f"✓ Exported to {filename}", file=sys.stderr)


def main():
    """CLI entry point."""
    # Load environment variables
    load_dotenv()
    client_id = os.getenv("SPOTIFY_CLIENT_ID")
    client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")

    # Validate credentials
    if not client_id or not client_secret:
        print("ERROR: Missing Spotify API credentials", file=sys.stderr)
        print("\nSetup instructions:", file=sys.stderr)
        print("1. Create app at https://developer.spotify.com/dashboard", file=sys.stderr)
        print("2. Create .env file with:", file=sys.stderr)
        print("   SPOTIFY_CLIENT_ID=your_client_id", file=sys.stderr)
        print("   SPOTIFY_CLIENT_SECRET=your_client_secret", file=sys.stderr)
        sys.exit(1)

    # Parse command-line arguments
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <episode_url_or_id> [--export]", file=sys.stderr)
        print(f"\nExamples:", file=sys.stderr)
        print(f"  {sys.argv[0]} https://open.spotify.com/episode/4gaCJVR2tBtdQT5aJh9bDI", file=sys.stderr)
        print(f"  {sys.argv[0]} 4gaCJVR2tBtdQT5aJh9bDI --export", file=sys.stderr)
        sys.exit(1)

    episode_input = sys.argv[1]
    export_flag = "--export" in sys.argv

    try:
        # Extract episode ID
        episode_id = extract_episode_id(episode_input)
        print(f"Looking up episode: {episode_id}...", file=sys.stderr)

        # Authenticate
        access_token = get_access_token(client_id, client_secret)

        # Get show ID from episode
        show_id, show_name = get_show_id_from_episode(episode_id, access_token)
        print(f"Found show: {show_name}", file=sys.stderr)
        print(f"Show ID: {show_id}", file=sys.stderr)

        # Fetch all episodes
        all_episodes = get_all_episodes(show_id, access_token)
        total_count = len(all_episodes)

        # Filter to numbered episodes only (starting with #)
        print(f"Filtering for episodes starting with '#'...", file=sys.stderr)
        numbered_episodes = filter_numbered_episodes(all_episodes)
        print(f"Found {len(numbered_episodes)} numbered episodes out of {total_count} total", file=sys.stderr)

        # Display results
        display_episodes(show_name, numbered_episodes, total_count)

        # Export if requested
        if export_flag:
            export_to_file(show_name, numbered_episodes, total_count)

    except requests.RequestException as e:
        print(f"ERROR: Network error - {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

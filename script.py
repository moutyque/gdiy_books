#!/usr/bin/env python3
"""
Scrapes GDIY podcast episodes for reading recommendations.
Handles the actual GDIY.fr site structure.
"""

import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import time
import re


def fetch_page(url: str, timeout: int = 15) -> str | None:
    """Fetch a page with proper headers and error handling."""
    headers = {
        'User-Agent': 'Mozilla/5.0 (compatible; GDIYScraper/1.0)'
    }
    try:
        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()
        return response.text
    except requests.RequestException as e:
        print(f"[ERROR] Failed to fetch {url}: {e}")
        return None


def extract_episode_urls(html: str, base_url: str) -> list[str]:
    """
    Extract all unique /podcast/* URLs from the episodes page.
    Filters out collection pages and navigation links.
    """
    soup = BeautifulSoup(html, 'html.parser')
    urls = set()

    for link in soup.find_all('a', href=True):
        href = link['href']
        # Match podcast episode URLs
        if '/podcast/' in href:
            full_url = urljoin(base_url, href)
            parsed = urlparse(full_url)

            # Only include individual episode pages, not the index
            if parsed.path != '/podcast/' and parsed.path.startswith('/podcast/'):
                urls.add(full_url)

    return sorted(list(urls))


def extract_recommendations(html: str) -> list[str]:
    """
    Find 'Les recommandations de lecture' heading and extract
    list items that follow it. Also handles variations like
    'Recommandations de lecture' or 'Les recommandations'.
    """
    soup = BeautifulSoup(html, 'html.parser')
    recommendations = []

    # Search pattern for recommendations heading (case-insensitive)
    pattern = re.compile(
        r'(les\s+)?recommandations?\s+(de\s+)?lecture',
        re.IGNORECASE
    )

    # Search in all potential heading and emphasis tags
    for element in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'strong', 'b', 'span']):
        text = element.get_text(strip=True)
        if pattern.search(text):
            print(f"       → Found recommendations heading: '{text}'")

            # Look for list in next siblings
            current = element
            for _ in range(5):  # Check next 5 siblings
                current = current.find_next_sibling()
                if not current:
                    break

                if current.name in ['ul', 'ol']:
                    for li in current.find_all('li', recursive=False):
                        rec_text = li.get_text(strip=True)
                        if rec_text:
                            recommendations.append(rec_text)
                    break

                # Sometimes recommendations are in a div or plain text
                if current.name == 'div':
                    nested_list = current.find(['ul', 'ol'])
                    if nested_list:
                        for li in nested_list.find_all('li'):
                            rec_text = li.get_text(strip=True)
                            if rec_text:
                                recommendations.append(rec_text)
                        break

            if recommendations:
                break

    return recommendations


def scrape_gdiy_recommendations(episodes_url: str, limit: int | None = None) -> list[str]:
    """
    Main function: scrape all recommendations from GDIY podcast episodes.

    Args:
        episodes_url: Base URL of the episodes page
        limit: Optional limit on number of episodes to process (for testing)
    """
    print(f"[INFO] Fetching episodes index: {episodes_url}")
    html = fetch_page(episodes_url)
    if not html:
        print("[ERROR] Could not fetch episodes page")
        return []

    episode_urls = extract_episode_urls(html, episodes_url)

    if limit:
        episode_urls = episode_urls[:limit]

    print(f"[INFO] Found {len(episode_urls)} episode URLs")

    all_recommendations = []
    episodes_with_recs = 0

    for i, url in enumerate(episode_urls, 1):
        print(f"[INFO] [{i}/{len(episode_urls)}] Processing: {url}")
        episode_html = fetch_page(url)

        if episode_html:
            recs = extract_recommendations(episode_html)
            if recs:
                episodes_with_recs += 1
                print(f"       ✓ Found {len(recs)} recommendation(s)")
                all_recommendations.extend(recs)
            else:
                print(f"       ⊘ No recommendations found")

        # Be polite to the server
        time.sleep(1)

    print(f"\n[SUMMARY] Processed {len(episode_urls)} episodes, "
          f"found recommendations in {episodes_with_recs} episodes")

    return all_recommendations


if __name__ == "__main__":
    EPISODES_URL = "https://www.gdiy.fr/episodes/"

    # For testing, you can set a limit: scrape_gdiy_recommendations(EPISODES_URL, limit=10)
    recommendations = scrape_gdiy_recommendations(EPISODES_URL)

    print("\n" + "=" * 70)
    print(f"TOTAL RECOMMENDATIONS COLLECTED: {len(recommendations)}")
    print("=" * 70 + "\n")

    if recommendations:
        for idx, rec in enumerate(recommendations, 1):
            print(f"{idx}. {rec}")
    else:
        print("No recommendations found. Possible reasons:")
        print("- The 'Les recommandations de lecture' section may not exist on these pages")
        print("- The HTML structure may have changed")
        print("- Try visiting a few episode URLs manually to verify content")

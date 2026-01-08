#!/usr/bin/env python3
"""
gem_catalogue_scraper.py

Scrapes technical specifications from GeM catalogue pages.
Uses the logic from app.py to fetch detailed specs from showCatalogue links.
"""

import requests
from bs4 import BeautifulSoup
from typing import Dict, List, Optional


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


def fetch_html(url: str) -> str:
    """Fetch HTML content from URL."""
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return resp.text


def extract_catalogue_title(soup: BeautifulSoup) -> str:
    """Extract catalogue title from page."""
    title_tag = soup.find("p", class_="phead")
    return title_tag.get_text(strip=True) if title_tag else "Catalogue Specifications"


def parse_spec_table(html: str) -> Dict:
    """
    Parse technical specification table from GeM catalogue page.

    Returns:
        {
            "title": str,
            "rows": int,
            "data": [
                {
                    "category": str,
                    "specification": str,
                    "allowed_values": str
                },
                ...
            ]
        }
    """
    soup = BeautifulSoup(html, "html.parser")

    title = extract_catalogue_title(soup)

    table = soup.find("table", class_="table-bordered")
    if not table:
        raise ValueError("Specification table not found")

    tbody = table.find("tbody") or table
    rows = tbody.find_all("tr")

    data = []
    current_category = None

    for tr in rows:
        tds = tr.find_all("td")
        if not tds:
            continue

        texts = [td.get_text(" ", strip=True) for td in tds]

        # CASE 1: rowspan category
        if tds[0].has_attr("rowspan"):
            current_category = texts[0]
            texts = texts[1:]

        # CASE 2: category + spec + value
        elif len(texts) == 3:
            current_category = texts[0]
            data.append(
                {
                    "category": current_category,
                    "specification": texts[1],
                    "allowed_values": texts[2],
                }
            )
            continue

        # CASE 3: category only
        elif len(texts) == 1:
            current_category = texts[0]
            continue

        # CASE 4: spec + value
        if len(texts) >= 2 and current_category:
            data.append(
                {
                    "category": current_category,
                    "specification": texts[0],
                    "allowed_values": texts[1],
                }
            )

    return {"title": title, "rows": len(data), "data": data}


def scrape_catalogue_specs(url: str) -> Optional[Dict]:
    """
    Scrape technical specifications from GeM catalogue URL.

    Args:
        url: GeM catalogue URL (showCatalogue link)

    Returns:
        Dictionary with title, rows, and data, or None if failed
    """
    try:
        html = fetch_html(url)
        result = parse_spec_table(html)

        if not result["data"]:
            return None

        return result

    except Exception as e:
        print(f"Error scraping catalogue {url}: {e}")
        return None


def extract_catalogue_links_from_json(json_data: dict) -> List[str]:
    """
    Extract showCatalogue links from JSON data.

    Args:
        json_data: Parsed JSON from pdf_pipeline output

    Returns:
        List of showCatalogue URLs
    """
    links = json_data.get("links", [])
    catalogue_links = []

    for link in links:
        uri = link.get("uri", "")
        if "showCatalogue" in uri:
            catalogue_links.append(uri)

    # Remove duplicates
    return list(set(catalogue_links))


def format_specs_as_text(specs_data: Dict) -> str:
    """
    Format scraped specifications as readable text.

    Args:
        specs_data: Result from scrape_catalogue_specs

    Returns:
        Formatted text string
    """
    if not specs_data or not specs_data.get("data"):
        return ""

    lines = [f"=== {specs_data['title']} ===\n"]

    current_category = None
    for item in specs_data["data"]:
        category = item["category"]
        spec = item["specification"]
        value = item["allowed_values"]

        # Print category header if changed
        if category != current_category:
            lines.append(f"\n[{category}]")
            current_category = category

        lines.append(f"  • {spec}: {value}")

    return "\n".join(lines)


if __name__ == "__main__":
    # Test with a sample URL
    import json
    import os

    test_json = "OUTPUT/GEM_2025_B_6990934.json"

    if os.path.exists(test_json):
        print(f"Testing with {test_json}...")

        with open(test_json, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Extract catalogue links
        catalogue_links = extract_catalogue_links_from_json(data)

        print(f"\nFound {len(catalogue_links)} catalogue link(s)")

        if catalogue_links:
            print(f"\nScraping first catalogue link...")
            print(f"URL: {catalogue_links[0]}\n")

            specs = scrape_catalogue_specs(catalogue_links[0])

            if specs:
                print(f"✅ Successfully scraped {specs['rows']} specifications\n")
                print(format_specs_as_text(specs))
            else:
                print("❌ Failed to scrape specifications")
    else:
        print(f"Test file not found: {test_json}")

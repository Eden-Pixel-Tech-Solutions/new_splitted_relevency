import requests
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict

# ---------------- APP ----------------
app = FastAPI(
    title="GeM Technical Specification Scraper API",
    description="Scrapes GeM catalogue technical specification tables",
    version="1.0.0"
)

# ---------------- CORS ----------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------- HEADERS ----------------
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# ---------------- FETCH HTML ----------------
def fetch_html(url: str) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return resp.text

# ---------------- PARSE TITLE ----------------
def extract_catalogue_title(soup: BeautifulSoup) -> str:
    title_tag = soup.find("p", class_="phead")
    return title_tag.get_text(strip=True) if title_tag else "Catalogue Specifications"

# ---------------- PARSE TABLE ----------------
def parse_spec_table(html: str) -> Dict:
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
            data.append({
                "category": current_category,
                "specification": texts[1],
                "allowed_values": texts[2]
            })
            continue

        # CASE 3: category only
        elif len(texts) == 1:
            current_category = texts[0]
            continue

        # CASE 4: spec + value
        if len(texts) >= 2 and current_category:
            data.append({
                "category": current_category,
                "specification": texts[0],
                "allowed_values": texts[1]
            })

    return {
        "title": title,
        "rows": len(data),
        "data": data
    }

# ---------------- API ----------------
@app.get("/scrape/catalogue")
def scrape_catalogue(url: str):
    try:
        html = fetch_html(url)
        result = parse_spec_table(html)

        if not result["data"]:
            raise HTTPException(
                status_code=422,
                detail="No specification data extracted"
            )

        return {
            "status": "success",
            **result
        }

    except requests.RequestException as e:
        raise HTTPException(status_code=400, detail=f"Request failed: {str(e)}")

    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

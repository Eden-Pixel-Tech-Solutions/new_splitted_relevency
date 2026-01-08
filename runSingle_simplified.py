#!/usr/bin/env python3
"""
runSingle_simplified.py

Simplified tender scraper that:
1. Gets bid number from user
2. Downloads and extracts PDF content using pdf_pipeline logic
3. Filters technical specifications and ATC from JSON
4. Displays results (no relevancy scoring)
"""

import os
import sys
import json
import time
import re
import mysql.connector
import subprocess
import shutil
from playwright.sync_api import sync_playwright
import requests
from openai import OpenAI
from datetime import datetime, timedelta  # Added for continuous monitoring


# Add helpers to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "helpers"))
from json_extractor import load_and_extract_from_json
from gem_catalogue_scraper import (
    extract_catalogue_links_from_json,
    scrape_catalogue_specs,
    format_specs_as_text,
)
from product_matcher import (
    load_analyser_products,
    find_matching_products,
    format_match_results,
)
from deviation_analyzer import analyze_deviations, save_deviation_report

# Try to import LLM-based product matcher
try:
    from ollama_product_matcher import find_best_product_with_llm
    from ollama_compliance_checker import test_ollama_connection

    USE_LLM_MATCHING = test_ollama_connection()
except:
    USE_LLM_MATCHING = False

# --------------------------------------------------------
# CONFIGURATION
# --------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.path.join(BASE_DIR, "PDF")
JSON_DIR = os.path.join(BASE_DIR, "OUTPUT")
EXTRACTOR_DIR = os.path.join(BASE_DIR, "extractor")
EXTRACTOR_PATH = os.path.join(EXTRACTOR_DIR, "url_pdf_extraction.py")

TEMP_PDF_DIR = "TEMP_PDF"
TEMP_OUT_DIR = "TEMP_OUT"

# Create directories
os.makedirs(PDF_DIR, exist_ok=True)
os.makedirs(JSON_DIR, exist_ok=True)

# Database config
DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "",
    "database": "tender_automation_with_ai",
}

# Model Config
MODEL_NAME = "gpt-4.1-nano"
gpt_client = OpenAI()


# --------------------------------------------------------
# UTILITIES
# --------------------------------------------------------


def safe_name(text):
    """Make filename safe."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", text)


def db_connect():
    """Connect to database."""
    return mysql.connector.connect(**DB_CONFIG)


# --------------------------------------------------------
# PDF EXTRACTION FUNCTIONS (from pdf_pipeline.py)
# --------------------------------------------------------


def extract_pdf_url(detail_url):
    """Extract PDF URL from tender detail page."""
    print(f"🔍 Extracting PDF URL from: {detail_url}")

    if detail_url.lower().endswith(".pdf"):
        return detail_url

    if "showbidDocument" in detail_url:
        return detail_url

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            page.goto(detail_url, timeout=60000, wait_until="domcontentloaded")
        except:
            browser.close()
            return detail_url

        links = page.query_selector_all("a")
        for link in links:
            href = link.get_attribute("href")
            if href and ".pdf" in href.lower():
                if href.startswith("/"):
                    href = "https://bidplus.gem.gov.in" + href
                browser.close()
                return href

        browser.close()
        return None


def download_pdf(pdf_url, bid_number):
    """Download PDF file."""
    safe_bid = safe_name(bid_number)
    pdf_path = os.path.join(PDF_DIR, f"{safe_bid}.pdf")

    # Skip if already exists
    if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 1000:
        print(f"⚠️  PDF already exists: {pdf_path}")
        return pdf_path

    print(f"📥 Downloading PDF...")
    r = requests.get(pdf_url, timeout=30)
    if r.status_code == 200:
        with open(pdf_path, "wb") as f:
            f.write(r.content)
        print(f"✅ PDF saved: {pdf_path}")
        return pdf_path

    return None


def extract_json_from_pdf(pdf_path, bid_number):
    """Extract JSON from PDF using extractor."""
    safe_bid = safe_name(bid_number)
    json_output_path = os.path.join(JSON_DIR, f"{safe_bid}.json")

    PY = sys.executable

    # Skip if JSON already exists
    if os.path.exists(json_output_path) and os.path.getsize(json_output_path) > 500:
        print(f"⚠️  JSON already exists: {json_output_path}")
        return json_output_path

    print(f"🔄 Extracting content from PDF...")

    # Create unique temp folders for this bid_number (thread-safe)
    import uuid

    unique_id = str(uuid.uuid4())[:8]
    temp_pdf_dir = f"TEMP_PDF_{safe_bid}_{unique_id}"
    temp_out_dir = f"TEMP_OUT_{safe_bid}_{unique_id}"

    # Reset temp folders
    if os.path.exists(temp_pdf_dir):
        shutil.rmtree(temp_pdf_dir)
    if os.path.exists(temp_out_dir):
        shutil.rmtree(temp_out_dir)

    os.makedirs(temp_pdf_dir, exist_ok=True)
    os.makedirs(temp_out_dir, exist_ok=True)

    try:
        # Copy PDF to temp
        temp_pdf_name = os.path.basename(pdf_path)
        temp_pdf_path = os.path.join(temp_pdf_dir, temp_pdf_name)
        shutil.copy(pdf_path, temp_pdf_path)

        # Run extractor
        cmd = [
            PY,
            EXTRACTOR_PATH,
            "--skip-download",
            "--pdf-folder",
            temp_pdf_dir,
            "--out-folder",
            temp_out_dir,
            "--extract-workers",
            "1",
        ]

        subprocess.run(cmd, capture_output=True)

        # Find output JSON
        temp_json_expected = os.path.join(temp_out_dir, f"{safe_bid}.json")

        if os.path.exists(temp_json_expected):
            shutil.move(temp_json_expected, json_output_path)
            print(f"✅ JSON extracted: {json_output_path}")
            return json_output_path

        # Try alternative naming
        alt_json_name = os.path.splitext(temp_pdf_name)[0] + ".json"
        alt_json_path = os.path.join(temp_out_dir, alt_json_name)

        if os.path.exists(alt_json_path):
            shutil.move(alt_json_path, json_output_path)
            print(f"✅ JSON extracted: {json_output_path}")
            return json_output_path

        print(f"❌ JSON extraction failed")
        return None

    finally:
        # Cleanup unique temp directories
        try:
            if os.path.exists(temp_pdf_dir):
                shutil.rmtree(temp_pdf_dir)
            if os.path.exists(temp_out_dir):
                shutil.rmtree(temp_out_dir)
        except:
            pass  # Ignore cleanup errors


def extract_item_category_from_json(json_path: str) -> str:
    """
    Extract 'Item Category' from JSON file.

    The JSON contains tables with ["/Item Category", "value"] format.
    This is more accurate than the database 'items' field which may be truncated.

    Returns: Item category string or None
    """
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Search through all pages and tables
        for page in data.get("pages", []):
            for table in page.get("tables", []):
                for row in table:
                    if isinstance(row, list) and len(row) >= 2:
                        if "/Item Category" in str(row[0]):
                            item_category = row[1].strip()
                            if item_category:
                                return item_category

        return None

    except Exception as e:
        print(f"⚠️  Failed to extract Item Category from JSON: {e}")
        return None


def find_and_download_atc(json_data, bid_number):
    ATC_BASE = "https://fulfilment.gem.gov.in/contract/"
    atc_url = None

    def scan(obj):
        nonlocal atc_url
        if isinstance(obj, dict):
            for v in obj.values():
                scan(v)
        elif isinstance(obj, list):
            for i in obj:
                scan(i)
        elif isinstance(obj, str) and ATC_BASE in obj:
            atc_url = obj

    scan(json_data)

    if not atc_url:
        print("ℹ️  No separate ATC document found")
        return None

    # Determine file extension from URL
    url_lower = atc_url.lower()
    is_docx = url_lower.endswith(".docx") or ".docx" in url_lower

    # Final PDF path
    atc_pdf_path = os.path.join(PDF_DIR, f"{safe_name(bid_number)}_ATC.pdf")

    if os.path.exists(atc_pdf_path):
        print("✅ ATC PDF already exists")
        return atc_pdf_path

    # Download the file
    r = requests.get(atc_url, timeout=30)
    if r.status_code != 200:
        print("❌ Failed to download ATC document")
        return None

    if is_docx:
        # Save as DOCX first
        temp_docx_path = os.path.join(PDF_DIR, f"{safe_name(bid_number)}_ATC.docx")
        with open(temp_docx_path, "wb") as f:
            f.write(r.content)

        print("✅ ATC DOCX downloaded, converting to PDF...")

        try:
            # Convert DOCX to PDF
            from docx2pdf import convert

            convert(temp_docx_path, atc_pdf_path)

            # Clean up temp DOCX
            os.remove(temp_docx_path)

            print("✅ ATC converted to PDF")
            return atc_pdf_path
        except Exception as e:
            print(f"❌ Failed to convert DOCX to PDF: {e}")
            print("   Please install: pip install docx2pdf")
            return None
    else:
        # Direct PDF download
        with open(atc_pdf_path, "wb") as f:
            f.write(r.content)
        print("✅ ATC PDF downloaded")
        return atc_pdf_path


def extract_atc_specs_with_gpt(atc_pdf_path):
    """Extract ATC specs using GPT, with robust error handling."""
    try:
        uploaded = gpt_client.files.create(
            file=open(atc_pdf_path, "rb"), purpose="assistants"
        )

        response = gpt_client.responses.create(
            model=MODEL_NAME,
            input=[
                {
                    "role": "system",
                    "content": [
                        {
                            "type": "input_text",
                            "text": (
                                "You are a tender analysis engine.\n"
                                "Extract ONLY technical specifications for the PRODUCT from "
                                "Acceptance Test Criteria (ATC).\n\n"
                                "STRICT RULES:\n"
                                "- Extract ONLY product-level TECHNICAL requirements\n"
                                "- Include parameters related to:\n"
                                "  • Instrument configuration\n"
                                "  • Measurement / assay principles\n"
                                "  • Capacity, throughput, sample handling\n"
                                "  • Hardware, software, electrical & safety specs\n"
                                "  • Certifications directly related to the device (e.g. CE, USFDA)\n\n"
                                "EXPLICITLY OMIT (DO NOT EXTRACT):\n"
                                "- AMC / CMC / Warranty duration\n"
                                "- Payment terms, pricing, cost estimation\n"
                                "- EMD, Bank Guarantee, Bid conditions\n"
                                "- Packing, marking, transport, logistics\n"
                                "- Documentation, legal, compliance paperwork\n"
                                "- Demonstration requirements\n"
                                "- Supply chain, commercial or contractual clauses\n\n"
                                "IMPORTANT:\n"
                                "- If a clause mixes technical + commercial content,\n"
                                "  extract ONLY the technical portion\n"
                                "- Do NOT rewrite or summarize commercial text\n"
                                "- Do NOT infer missing specs\n\n"
                                "Return STRICT JSON only."
                            ),
                        }
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": (
                                "{\n"
                                '  "atc_present": true | false,\n'
                                '  "technical_specifications_from_atc": {\n'
                                '    "<spec>": "<value>"\n'
                                "  }\n"
                                "}"
                            ),
                        },
                        {"type": "input_file", "file_id": uploaded.id},
                    ],
                },
            ],
        )

        # Parse response
        try:
            result = json.loads(response.output_text)
            return result
        except json.JSONDecodeError:
            print("❌ GPT returned invalid ATC JSON")
            print(f"   Response: {response.output_text[:200]}...")
            # Return empty structure instead of None
            return {"atc_present": False, "technical_specifications_from_atc": {}}

    except Exception as e:
        print(f"❌ ATC extraction error: {e}")
        # Return empty structure instead of None
        return {"atc_present": False, "technical_specifications_from_atc": {}}


def merge_specs(pdf_specs, catalogue_specs, atc_specs):
    merged = {}
    merged.update(pdf_specs or {})
    merged.update(catalogue_specs or {})

    if atc_specs and atc_specs.get("technical_specifications_from_atc"):
        merged.update(atc_specs["technical_specifications_from_atc"])

    return merged


# --------------------------------------------------------
# MAIN WORKFLOW
# --------------------------------------------------------
def split_items_with_gpt(items_text: str):
    """
    Use GPT-4 to intelligently extract individual product items from tender text.

    Handles complex formats like:
    - "5 Part Hematology Analyzer (Q2), Semi Auto Biochemistry (Q1)"
    - "5 Part Automated Hematology Analyser for 5 Part Automated Hematology Analyser (V2) (Q2) , SemiAutomatic Bio Chemistry Analyser for Semi Automatic Bio Chemistry Analyser (Q2)"

    Returns: List of clean product names
    """
    if not items_text or len(items_text.strip()) < 5:
        return []

    prompt = f"""Extract individual medical equipment/product names from this tender description.

TENDER TEXT:
{items_text}

RULES:
1. Return ONLY the distinct product names
2. Remove quantity markers like (Q2), (Q1), (V2)
3. Remove duplicate mentions of the same product
4. Clean up redundant text (e.g., "for 5 Part Analyzer" → "5 Part Analyzer")
5. Each product should be on a new line
6. If only ONE product, return just that product name

EXAMPLES:
Input: "5 Part Automated Hematology Analyser (V2) (Q2) , Semi Automatic Bio Chemistry Analyser (Q2)"
Output:
5 Part Automated Hematology Analyser
Semi Automatic Bio Chemistry Analyser

Input: "5 Part Automated Hematology Analyser for 5 Part Automated Hematology Analyser (V2) (Q2)"
Output:
5 Part Automated Hematology Analyser

Respond with ONLY the product names, one per line, nothing else."""

    try:
        response = gpt_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "You are a medical equipment tender parsing expert.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=200,
        )

        result = response.choices[0].message.content.strip()

        # Display GPT response
        print(f"   GPT-4 Response:\n{result}\n")

        # Split by newlines and clean
        items = []
        for line in result.split("\n"):
            line = line.strip()
            # Remove leading numbers/bullets
            line = re.sub(r"^\d+[\.\)]\s*", "", line)
            line = re.sub(r"^[-•]\s*", "", line)

            if len(line) > 4:
                items.append(line)

        return items if items else [items_text.strip()]

    except Exception as e:
        print(f"⚠️  GPT item parsing failed: {e}")
        # Fallback to simple comma split
        return split_items_simple(items_text)


def split_items_simple(items_text: str):
    """
    Fallback: Simple comma-based splitting.
    """
    if not items_text:
        return []

    text = items_text.replace("\n", ",").replace("\r", ",")
    raw_items = [i.strip() for i in text.split(",")]

    cleaned_items = []
    for item in raw_items:
        item = re.sub(r"\(Q\d+\)", "", item, flags=re.IGNORECASE)
        item = re.sub(r"\(V\d+\)", "", item, flags=re.IGNORECASE)
        item = re.sub(r"\s+", " ", item).strip()

        if len(item) > 4:
            cleaned_items.append(item)

    return list(dict.fromkeys(cleaned_items))


def predict_department(item_description: str) -> str:
    """
    Predict which department/category an item belongs to.
    Returns: "analyser", "endo", "rapid_elisa", "systempacks", "reagents", or None
    """
    if not item_description:
        return None

    t = item_description.lower()

    # Check analyser FIRST (before reagents) to avoid "Coagulation Analyser Reagent" being classified as reagents
    if any(
        k in t
        for k in [
            "hematology",
            "haematology",
            "biochemistry",
            "electrolyte",
            "analyser",
            "analyzer",
            "coagulation",
        ]
    ):
        return "analyser"

    # Check reagents SECOND (after analyzer check)
    # Load and check reagents keywords from JSON
    reagents_keywords_path = os.path.join(
        os.path.dirname(__file__), "reagents_keywords.json"
    )
    try:
        with open(reagents_keywords_path, "r", encoding="utf-8") as f:
            reagents_keywords_data = json.load(f)
            reagents_keywords = reagents_keywords_data.get("keywords", [])

        # Check if item matches any reagents keyword
        for keyword in reagents_keywords:
            if keyword.lower() in t:
                return "reagents"
    except Exception as e:
        # Fallback to basic reagents keywords if file not found
        if any(
            k in t
            for k in [
                "reagent",
                "fluid stable",
                "freeze dried",
                "fsr",
                "fdr",
                "gluquant",
                "floquant",
                "clotquant",
                "quantilyte",
            ]
        ):
            return "reagents"

    # Load and check endo keywords from JSON
    endo_keywords_path = os.path.join(os.path.dirname(__file__), "endo_keywords.json")
    try:
        with open(endo_keywords_path, "r", encoding="utf-8") as f:
            endo_keywords = json.load(f)

        # Check if item matches any endo keyword
        for keyword in endo_keywords.keys():
            if keyword.lower() in t:
                return "endo"
    except Exception as e:
        # Fallback to basic endo keywords if file not found
        if any(
            k in t
            for k in ["suture", "mesh", "stapler", "bone wax", "surgical", "catgut"]
        ):
            return "endo"

    # Load and check rapid_elisa keywords from JSON
    rapid_keywords_path = os.path.join(
        os.path.dirname(__file__), "rapid_elisa_keywords.json"
    )
    try:
        with open(rapid_keywords_path, "r", encoding="utf-8") as f:
            rapid_keywords_data = json.load(f)
            rapid_keywords = rapid_keywords_data.get("keywords", [])

        # Check if item matches any rapid_elisa keyword
        for keyword in rapid_keywords:
            if keyword.lower() in t:
                return "rapid_elisa"
    except Exception as e:
        # Fallback to basic rapid/elisa keywords if file not found
        if any(
            k in t
            for k in [
                "elisa",
                "rapid",
                "hiv",
                "hcv",
                "hbsag",
                "dengue",
                "malaria",
                "typhoid",
            ]
        ):
            return "rapid_elisa"

    # Load and check systempacks keywords from JSON
    systempacks_keywords_path = os.path.join(
        os.path.dirname(__file__), "systempacks_keywords.json"
    )
    try:
        with open(systempacks_keywords_path, "r", encoding="utf-8") as f:
            systempacks_keywords_data = json.load(f)
            systempacks_keywords = systempacks_keywords_data.get("keywords", [])

        # Check if item matches any systempacks keyword
        for keyword in systempacks_keywords:
            if keyword.lower() in t:
                return "systempacks"
    except Exception as e:
        # Fallback to basic systempacks keywords if file not found
        if any(
            k in t
            for k in [
                "system pack",
                "reagent",
                "glucose",
                "cholesterol",
                "creatinine",
                "albumin",
                "alkaline phosphatase",
                "aq 100",
                "aq 200",
                "aq 400",
            ]
        ):
            return "systempacks"

    return None


def process_single_tender(bid_number):
    """Process a single tender by bid number."""
    print(f"\n{'='*60}")
    print(f"Processing Tender: {bid_number}")
    print(f"{'='*60}\n")

    # Step 1: Get tender details from database
    print("📊 Fetching tender details from database...")
    conn = db_connect()
    cur = conn.cursor(dictionary=True)

    cur.execute(
        """
        SELECT bid_number, detail_url, items
        FROM gem_tenders
        WHERE bid_number = %s
    """,
        (bid_number,),
    )

    tender = cur.fetchone()
    cur.close()
    conn.close()

    if not tender:
        print(f"⚠️  Tender not found in database: {bid_number}")
        print(f"🌐 Attempting to scrape from GeM website...")

        # Construct GeM detail URL from bid number
        # Format: https://bidplus.gem.gov.in/bidding/bid/showbidDetails/{encoded_id}
        # The bid number format is GEM/YYYY/B/NNNNNNN
        # We need to construct the detail URL
        detail_url = (
            f"https://bidplus.gem.gov.in/bidding/bid/showbidDetails/{bid_number}"
        )

        # Create a minimal tender dict for processing
        tender = {
            "bid_number": bid_number,
            "detail_url": detail_url,
            "items": "Unknown - will be extracted from PDF",
        }
        print(f"✅ Constructed GeM URL: {detail_url}")
    else:
        print(f"✅ Found tender: {tender['items'][:30]}...")
    detail_url = tender["detail_url"]

    # ============================================================
    # RELEVANCY CHECK (NEW)
    # ============================================================
    print("\n" + "=" * 60)
    print("🔍 CHECKING TENDER RELEVANCY")
    print("=" * 60)

    # Import relevancy checker
    from helpers.gpt_relevancy_checker import check_tender_relevancy

    # Use tender items/title for relevancy check
    tender_title = tender.get("items", "Unknown Tender")
    print(f"📋 Tender: {tender_title}")

    # Check relevancy with GPT
    relevancy_result = check_tender_relevancy(tender_title, use_gpt4=False)

    print(f"\n🤖 GPT Relevancy Check:")
    print(f"   Result: {relevancy_result['relevancy'].upper()}")
    print(f"   Reason: {relevancy_result['reason']}")

    # Decision based on relevancy
    if relevancy_result["relevancy"] == "no":
        print("\n" + "=" * 60)
        print("❌ TENDER NOT RELEVANT TO MERIL")
        print("=" * 60)
        print(f"   Reason: {relevancy_result['reason']}")
        print("   ⏭️  Skipping tender processing")

        # Save to database with "not_relevant" status
        from helpers.db_saver import save_tender_results

        save_tender_results(
            bid_no=bid_number,
            tender_title=tender_title,
            relevancy_check=relevancy_result,
            suggested_products=[],  # No products for irrelevant tenders
            deviation_tables={},  # No deviation tables
            atc={},  # No ATC data
            status="not_relevant",
        )

        print("\n✅ Saved as 'Not Relevant' to database")
        return

    if relevancy_result["relevancy"] == "doubt":
        print("\n⚠️  Relevancy uncertain - proceeding with caution...")

    if relevancy_result["relevancy"] == "yes":
        print("\n✅ Tender is relevant - proceeding with full processing...")

    print("=" * 60 + "\n")

    # Step 2: Extract PDF URL
    print(f"🔍 Extracting PDF URL from: {detail_url}")
    pdf_url = extract_pdf_url(detail_url)
    if not pdf_url:
        print("❌ No PDF URL found in tender page")
        return

    print(f"✅ PDF URL: {pdf_url}")

    # Step 3: Download PDF
    pdf_path = download_pdf(pdf_url, bid_number)
    if not pdf_path:
        print("❌ Failed to download PDF")
        return

    # Step 4: Extract JSON from PDF
    json_path = extract_json_from_pdf(pdf_path, bid_number)
    if not json_path:
        print("❌ Failed to extract JSON from PDF")
        return

    # Step 5: Extract Technical Specs and ATC from JSON
    print(f"\n🔍 Analyzing JSON content...")

    # Extract Item Category from JSON (more accurate than DB field)
    item_category_from_json = extract_item_category_from_json(json_path)

    if item_category_from_json:
        print(f"✅ Item Category from JSON: {item_category_from_json[:100]}...")
        raw_items_text = item_category_from_json
    else:
        print(f"⚠️  Using database items field as fallback")
        # raw_items_text already set from database

    result = load_and_extract_from_json(json_path, raw_items_text)

    if not result:
        print("❌ Failed to load and analyze JSON")
        return

    # Step 7: Scrape detailed technical specs from GeM catalogue FIRST
    print(f"\n🌐 Fetching detailed technical specifications from GeM catalogue...")

    # Load JSON data to extract catalogue links
    with open(json_path, "r", encoding="utf-8") as f:
        json_data = json.load(f)

    # ---------------- ATC PROCESSING ----------------
    print("\n📎 Checking for ATC document...")
    atc_pdf_path = find_and_download_atc(json_data, bid_number)

    atc_specs = None
    if atc_pdf_path:
        print("🧠 Extracting ATC specs using GPT...")
        atc_specs = extract_atc_specs_with_gpt(atc_pdf_path)

        print("✅ ATC Specs Extracted:")
        print(json.dumps(atc_specs, indent=2))
    else:
        print("ℹ️ No separate ATC document found")

    catalogue_links = extract_catalogue_links_from_json(json_data)
    catalogue_specs = None
    all_catalogue_specs = []  # Store all scraped specs

    if catalogue_links:
        print(f"   Found {len(catalogue_links)} catalogue link(s)")

        # Scrape ALL catalogue links
        for idx, link in enumerate(catalogue_links, 1):
            print(f"   Scraping {idx}/{len(catalogue_links)}: {link[:80]}...")
            specs = scrape_catalogue_specs(link)

            if specs:
                all_catalogue_specs.append(specs)
                print(f"   ✅ Successfully scraped {specs['rows']} specifications")
            else:
                print(f"   ⚠️  Failed to scrape link {idx}")

        # Use the first one for backwards compatibility (will be updated later)
        if all_catalogue_specs:
            catalogue_specs = all_catalogue_specs[0]
            print(
                f"\n   📊 Total: Scraped {len(all_catalogue_specs)} specification set(s)"
            )
    else:
        print(f"   ⚠️  No catalogue links found in PDF")

    # Step 6: Parse items with GPT-4 (AFTER scraping, using all specs)
    print(f"\n🤖 Using GPT-4 to parse tender items...")

    if all_catalogue_specs and len(all_catalogue_specs) > 1:
        # Multiple specs found - create one item per spec with its details
        print(
            f"   📋 Creating {len(all_catalogue_specs)} items from specification sets..."
        )
        tender_items = []
        for idx, spec in enumerate(all_catalogue_specs, 1):
            # Build detailed item description from ALL specs
            item_parts = []

            if "data" in spec and spec["data"]:
                # Extract ALL key specifications into a dict
                spec_dict = {}
                for row in spec["data"]:
                    if "specification" in row and "allowed_values" in row:
                        spec_dict[row["specification"]] = row["allowed_values"]

                # Build description with key specs in logical order
                material = spec_dict.get("Suture Material (Medical Grade)", "")
                suture_type = spec_dict.get("Type of Suture", "")
                size = spec_dict.get("Suture Size", "")
                length = spec_dict.get("Suture Length (±2cm)", "")
                needle_type = spec_dict.get("Type of Needle", "")
                needle_length = spec_dict.get("Needle Length (±0.5mm)", "")
                needle_shape = spec_dict.get("Needle Shape (Curvature)", "")
                construction = spec_dict.get("Construction", "")

                # Create detailed description
                if material:
                    item_parts.append(material)
                if suture_type:
                    item_parts.append(suture_type)
                if size:
                    item_parts.append(f"Size {size}")
                if length:
                    item_parts.append(length)
                if needle_shape:
                    item_parts.append(needle_shape)
                if needle_type:
                    item_parts.append(needle_type)
                if needle_length:
                    item_parts.append(needle_length)
                if construction:
                    item_parts.append(construction)

            # Create final item description
            if item_parts:
                item_desc = " ".join(item_parts)
            else:
                item_desc = spec.get("title", f"Item {idx}")

            tender_items.append(item_desc)
    else:
        # Fallback to old method if no specs or only one spec
        tender_items = split_items_with_gpt(raw_items_text)

    print(f"🧾 Found {len(tender_items)} individual item(s) in tender")

    # Display results
    print(f"\n{'='*60}")
    print("TECHNICAL SPECIFICATIONS EXTRACTION")
    print(f"{'='*60}\n")

    print(f"📄 Source File: {result['source_file']}")
    print(f"📖 Total Pages: {result['num_pages']}")

    # Display detailed catalogue specifications (if available)
    if catalogue_specs:
        print(f"\n{'─'*60}")
        print("🌐 TECHNICAL SPECIFICATIONS (from GeM Catalogue)")
        print(f"{'─'*60}")
        print(format_specs_as_text(catalogue_specs))
    else:
        # Fallback to PDF specs if catalogue scraping failed
        print(f"\n{'─'*60}")
        print("📋 TECHNICAL SPECIFICATIONS (from PDF)")
        print(f"{'─'*60}")
        if result["technical_specs"]:
            print(result["technical_specs"])
        else:
            print("❌ No technical specifications found")

    # Step 7: Find matching products from analyser.json
    print(f"\n🔍 Processing items for product matching...")

    products = load_analyser_products()
    if not products:
        print("⚠️ analyser.json not loaded")
        return

    print(f"   Loaded {len(products)} products from analyser.json")

    # ============================================================
    # RESULT COLLECTION (NEW) - for database storage
    # ============================================================
    suggested_products_list = []  # List of all suggested products
    deviation_tables_dict = {}  # Dict of deviation tables per item

    # Process each item
    spec_index = 0  # Track which catalogue spec to use for each item

    final_results = []
    # The original spec_index was here, but it's now moved into the new block for clarity.

    for idx, item in enumerate(tender_items, 1):
        print(f"\n{'─'*60}")
        print(f"🧪 ITEM {idx}: {item}")
        print(f"{'─'*60}")

        # 🔒 DEPARTMENT ROUTING (Issue #2 fix)
        dept = predict_department(item)

        if not dept:
            print("   🚫 Item not in our domain → skipped")
            spec_index += 1  # Still increment spec_index even if skipped
            continue

        if dept == "analyser":
            products = load_analyser_products()
        elif dept == "endo":
            # Load endo products
            try:
                with open("endo_normalized.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            except Exception as e:
                print(f"   ❌ Failed to load endo_normalized.json: {e}")
                spec_index += 1  # Still increment spec_index even if failed
                continue
        elif dept == "rapid_elisa":
            # Load rapid_elisa products
            try:
                with open("rapid_elisa.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            except Exception as e:
                print(f"   ❌ Failed to load rapid_elisa.json: {e}")
                spec_index += 1  # Still increment spec_index even if failed
                continue
        elif dept == "systempacks":
            # Load systempacks products
            try:
                with open("system_packs.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            except Exception as e:
                print(f"   ❌ Failed to load system_packs.json: {e}")
                spec_index += 1  # Still increment spec_index even if failed
                continue
        elif dept == "reagents":
            # Load reagents products
            try:
                with open("reagents.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            except Exception as e:
                print(f"   ❌ Failed to load reagents.json: {e}")
                spec_index += 1  # Still increment spec_index even if failed
                continue
        else:
            print(f"   ⚠️  Unknown department: {dept}")
            spec_index += 1  # Still increment spec_index even if unknown
            continue

        if not products:
            print("   ⚠️  Failed to load product database")
            spec_index += 1  # Still increment spec_index even if failed
            continue

        # Display correct database name
        if dept == "endo":
            db_name = "endo_normalized.json"
        elif dept == "rapid_elisa":
            db_name = "rapid_elisa.json"
        elif dept == "systempacks":
            db_name = "system_packs.json"
        elif dept == "reagents":
            db_name = "reagents.json"
        else:
            db_name = f"{dept}.json"

        print(f"   ✅ Loaded {len(products)} products from {db_name}")

        # Prepare tech specs - use item-specific catalogue specs if available
        pdf_specs = result.get("technical_specs_dict", {})

        catalogue_specs_dict = {}
        # Use the corresponding catalogue spec for this item (if multiple specs were scraped)
        item_catalogue_spec = None
        if all_catalogue_specs and len(all_catalogue_specs) > 1:
            # Use spec_index instead of idx to handle skipped items correctly
            if spec_index < len(all_catalogue_specs):
                item_catalogue_spec = all_catalogue_specs[spec_index]
                print(f"   📋 Using catalogue spec #{spec_index + 1} for this item")
        else:
            # Use the single catalogue spec for all items
            item_catalogue_spec = catalogue_specs

        if item_catalogue_spec and item_catalogue_spec.get("data"):
            for spec in item_catalogue_spec["data"]:
                catalogue_specs_dict[spec["specification"]] = spec["allowed_values"]

        tech_specs_for_matching = merge_specs(
            pdf_specs, catalogue_specs_dict, atc_specs
        )

        spec_index += 1  # Increment after using the spec

        # Try LLM first
        if USE_LLM_MATCHING:
            matches = find_best_product_with_llm(
                tender_category=item,
                tender_specs=tech_specs_for_matching,
                products=products,
                department=dept,
                top_k=1,
            )
        else:
            matches = find_matching_products(
                tender_category=item,
                technical_specs=tech_specs_for_matching,
                products=products,
                department=dept,
                top_k=1,
                min_score=0.3,
            )

        # 🔥 IMPORTANT RULE: silently skip if no product matches
        if not matches:
            print("   ❌ No product matched → item skipped")
            continue

        top_match = matches[0]
        product = top_match["product"]

        print(f"   ✅ Matched Product: {product.get('instrument_name')}")
        if USE_LLM_MATCHING:
            print(f"   🤖 Relevancy: {top_match.get('relevancy_score')}%")
        else:
            print(f"   📊 Score: {top_match['combined_score']:.2%}")

        # Generate deviation
        print(f"\n   📊 Generating deviation analysis...")
        deviation_report = analyze_deviations(
            tender_specs=tech_specs_for_matching,
            product=product,
            match_score=top_match.get(
                "relevancy_score", top_match.get("combined_score", 0)
            )
            / 100,
            department=dept,  # Pass department for endo-specific analysis
        )

        # Save deviation report for this item
        safe_bid = re.sub(r"[^A-Za-z0-9_-]", "_", bid_number)
        safe_item = re.sub(r"[^A-Za-z0-9_-]", "_", item[:30])  # First 30 chars
        report_path = os.path.join(JSON_DIR, f"{safe_bid}_{safe_item}_deviation.json")
        save_deviation_report(deviation_report, report_path)

        print(f"   ✅ Deviation report saved: {os.path.basename(report_path)}")

        # Display compliance summary
        print(f"\n   📋 COMPLIANCE SUMMARY:")
        print(f"   Relevancy Score: {deviation_report['relevancy_score']}%")
        complied = sum(
            1 for d in deviation_report["deviations"] if d["status"] == "Complied"
        )
        total = len(deviation_report["deviations"])
        print(f"   Complied: {complied}/{total} specifications")

        # ============================================================
        # COLLECT RESULTS FOR DATABASE (NEW)
        # ============================================================
        suggested_products_list.append(
            {
                "item_category": item,
                "suggested_product_code": product.get(
                    "product_code", product.get("instrument_name", "N/A")
                ),
                "suggested_product_name": product.get(
                    "product_name", product.get("instrument_name", "N/A")
                ),
                "department": dept,
                "match_score": (
                    round(matches[0]["combined_score"] * 100, 2) if matches else 0.0
                ),
            }
        )

        deviation_tables_dict[f"item_{idx}"] = deviation_report["deviations"]

        final_results.append(
            {
                "item": item,
                "product": product.get("instrument_name"),
                "deviation_report": deviation_report,
            }
        )

    # ❌ DISABLED: Global product matching (Issue #1 fix)
    # Reason: Matching must be ITEM-WISE, not tender-wise
    # This block was causing wrong products to be shown for multi-item tenders
    #
    # # Load products
    # products = load_analyser_products()
    #
    # if products:
    #     print(f"   Loaded {len(products)} products from analyser.json")
    #
    #     # Prepare technical specs for matching
    #     pdf_specs = result.get("technical_specs_dict", {})
    #
    #     catalogue_specs_dict = {}
    #     if catalogue_specs and catalogue_specs.get("data"):
    #         for spec in catalogue_specs["data"]:
    #             catalogue_specs_dict[spec["specification"]] = spec["allowed_values"]
    #
    #     tech_specs_for_matching = merge_specs(
    #         pdf_specs, catalogue_specs_dict, atc_specs
    #     )
    #
    #     # Find matches using LLM or keyword-based matching
    #     if USE_LLM_MATCHING:
    #         print(f"   🤖 Using LLM for intelligent product matching...")
    #         matches = find_best_product_with_llm(
    #             tender_category=raw_items_text,
    #             tender_specs=tech_specs_for_matching,
    #             products=products,
    #             top_k=1,
    #         )
    #     else:
    #         print(f"   📊 Using keyword-based matching...")
    #         matches = find_matching_products(
    #             tender_category=raw_items_text,
    #             technical_specs=tech_specs_for_matching,
    #             products=products,
    #             top_k=1,
    #             min_score=0.3,
    #         )
    #
    #     if matches:
    #         top_match = matches[0]
    #
    #         print(f"\n{'─'*60}")
    #         print("🎯 TOP MATCHING PRODUCT")
    #         print(f"{'─'*60}")
    #         print(f"Product: {top_match['product'].get('instrument_name', 'N/A')}")
    #
    #         # Display score based on matching method
    #         if USE_LLM_MATCHING:
    #             print(f"LLM Relevancy Score: {top_match.get('relevancy_score', 0)}%")
    #         else:
    #             print(f"Match Score: {top_match['combined_score']:.2%}")
    #
    #         print(f"Type: {top_match['product'].get('type', 'N/A')}")
    #
    #         # Generate detailed deviation analysis
    #         print(f"\n📊 Generating deviation analysis...")
    #
    #         deviation_report = analyze_deviations(
    #             tender_specs=tech_specs_for_matching,
    #             product=top_match["product"],
    #             match_score=top_match.get(
    #                 "relevancy_score", top_match.get("combined_score", 0)
    #             )
    #             / 100,
    #         )
    #
    #         # Save to JSON file
    #         safe_bid = re.sub(r"[^A-Za-z0-9_-]", "_", bid_number)
    #         report_path = os.path.join(JSON_DIR, f"{safe_bid}_deviation_report.json")
    #         save_deviation_report(deviation_report, report_path)
    #
    #         print(f"   ✅ Deviation report saved: {report_path}")
    #
    #         # Display JSON
    #         print(f"\n{'─'*60}")
    #         print("📋 DEVIATION ANALYSIS (JSON)")
    #         print(f"{'─'*60}")
    #         print(json.dumps(deviation_report, indent=2))
    #     else:
    #         print(f"   ⚠️  No matching products found (score below threshold)")
    # else:
    #     print(f"   ⚠️  Failed to load analyser.json")

    print(f"\n{'='*60}")
    print("✅ Processing Complete!")
    print(f"{'='*60}\n")

    # ============================================================
    # SAVE RESULTS TO DATABASE (NEW)
    # ============================================================
    from helpers.db_saver import save_tender_results

    # Prepare ATC data (technical specs and ATC from PDF)
    atc_data = {
        "technical_specs": result.get("technical_specs", []),
        "atc": result.get("atc", []),
    }

    # Save tender processing results
    save_tender_results(
        bid_no=bid_number,
        tender_title=tender_title,
        relevancy_check=relevancy_result,
        suggested_products=suggested_products_list,
        deviation_tables=deviation_tables_dict,
        atc=atc_data,
        status="completed",
    )

    # Save to database (optional)
    save_to_database(bid_number, detail_url, pdf_url, pdf_path, json_path, result)

    # ============================================================
    # CLEANUP: Delete all temporary files (keep only main JSON)
    # ============================================================
    print("\n🗑️  Cleaning up temporary files...")

    deleted_count = 0

    try:
        # 1. Delete PDF file
        if pdf_path and os.path.exists(pdf_path):
            os.remove(pdf_path)
            print(f"   ✅ Deleted PDF: {os.path.basename(pdf_path)}")
            deleted_count += 1

        # 2. Delete all deviation JSON files in OUTPUT directory
        output_dir = os.path.join(os.path.dirname(__file__), "OUTPUT")
        if os.path.exists(output_dir):
            safe_bid = re.sub(r"[^A-Za-z0-9_-]", "_", bid_number)

            # Find all deviation files for this bid
            for filename in os.listdir(output_dir):
                if filename.startswith(safe_bid) and filename.endswith(
                    "_deviation.json"
                ):
                    deviation_file = os.path.join(output_dir, filename)
                    try:
                        os.remove(deviation_file)
                        print(f"   ✅ Deleted deviation file: {filename}")
                        deleted_count += 1
                    except:
                        pass

        if deleted_count > 0:
            print(f"   🎯 Total files deleted: {deleted_count}")
        else:
            print(f"   ℹ️  No temporary files to delete")

    except Exception as e:
        print(f"   ⚠️  Cleanup error: {e}")


def save_to_database(
    bid_number, detail_url, pdf_url, pdf_path, json_path, extraction_result
):
    """Save extraction results to database (without pdf_path since PDFs are deleted)."""
    conn = db_connect()
    cursor = conn.cursor()

    # Save to gem_tender_docs (pdf_path is NULL since we delete PDFs)
    cursor.execute(
        """
        INSERT INTO gem_tender_docs (bid_number, detail_url, pdf_url, json_path)
        VALUES (%s,%s,%s,%s)
        ON DUPLICATE KEY UPDATE
            pdf_url = VALUES(pdf_url),
            json_path = VALUES(json_path),
            updated_at = CURRENT_TIMESTAMP
    """,
        (bid_number, detail_url, pdf_url, json_path),
    )

    conn.commit()
    cursor.close()
    conn.close()

    print(f"💾 Saved to database: gem_tender_docs")
    print(f"   📋 JSON Path: {json_path}")


def process_batch_tenders(batch_size=20, continuous=False, max_workers=10):
    """
    Fetch and process multiple tenders automatically with parallel processing.

    Args:
        batch_size: Number of tenders to process in one batch
        continuous: If True, run continuously checking every 30 minutes
        max_workers: Number of parallel workers (default: 10)
    """
    from helpers.db_saver import fetch_unprocessed_tenders, save_tender_results
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import time
    import threading

    iteration = 0

    # Thread-safe counter for progress tracking
    progress_lock = threading.Lock()

    def process_tender_safe(tender, idx, total):
        """Thread-safe wrapper for processing a single tender."""
        bid_number = tender["bid_number"]

        try:
            with progress_lock:
                print("\n" + "=" * 60)
                print(f"📦 PROCESSING ITEM {idx}/{total} (Worker Thread)")
                print("=" * 60)
                print(f"Bid Number: {bid_number}")
                print(f"Tender: {tender['items'][:80]}...")
                print("=" * 60 + "\n")

            # Process the tender
            process_single_tender(bid_number)
            return ("success", bid_number, None)

        except KeyboardInterrupt:
            return ("interrupted", bid_number, None)

        except Exception as e:
            with progress_lock:
                print(f"\n❌ Error processing {bid_number}: {e}")

            # Save error to database
            try:
                save_tender_results(
                    bid_no=bid_number,
                    tender_title=tender.get("items", "Unknown"),
                    relevancy_check={"relevancy": "error", "reason": str(e)[:200]},
                    suggested_products=[],
                    deviation_tables={},
                    atc={},
                    status="failed",
                )
                with progress_lock:
                    print(f"💾 Saved error status to database")
            except:
                pass

            return ("failed", bid_number, str(e))

    while True:
        iteration += 1

        print("\n" + "=" * 60)
        if continuous:
            print(f"🔄 CONTINUOUS MONITORING MODE - Iteration #{iteration}")
        else:
            print("🔄 BATCH PROCESSING MODE")
        print(f"⚙️  Using {max_workers} parallel workers")
        print("=" * 60)

        # Get total count first
        conn = db_connect()
        cursor = conn.cursor()

        # Count total unprocessed tenders
        cursor.execute(
            """
            SELECT COUNT(*) as count
            FROM gem_tenders 
            WHERE bid_number NOT IN (
                SELECT bid_no FROM tender_processing_results
            )
            AND items IS NOT NULL
            AND detail_url IS NOT NULL
        """
        )
        total_unprocessed = cursor.fetchone()[0]
        cursor.close()
        conn.close()

        print(f"\n📊 Total unprocessed tenders in database: {total_unprocessed:,}")
        print(f"📦 Fetching up to {batch_size:,} tender(s) for this batch...\n")

        # Fetch unprocessed tenders
        tenders = fetch_unprocessed_tenders(batch_size)

        if not tenders:
            if continuous:
                print("✅ No unprocessed tenders found!")
                print(f"⏰ Waiting 30 minutes before next check...")
                print(
                    f"   Next check at: {(datetime.now() + timedelta(minutes=30)).strftime('%H:%M:%S')}"
                )
                time.sleep(1800)  # 30 minutes = 1800 seconds
                continue
            else:
                print("✅ No unprocessed tenders found!")
                return

        print(f"📋 Found {len(tenders)} tender(s) to process")
        print(f"🚀 Starting parallel processing with {max_workers} workers...\n")

        # Process tenders in parallel
        success_count = 0
        failed_count = 0
        interrupted = False

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks
            future_to_tender = {
                executor.submit(process_tender_safe, tender, idx, len(tenders)): tender
                for idx, tender in enumerate(tenders, 1)
            }

            # Process completed tasks
            for future in as_completed(future_to_tender):
                status, bid_number, error = future.result()

                if status == "success":
                    success_count += 1
                elif status == "failed":
                    failed_count += 1
                elif status == "interrupted":
                    interrupted = True
                    break

        if interrupted:
            print("\n\n⚠️  Batch processing interrupted by user")
            if continuous:
                print("🛑 Stopping continuous monitoring...")
            return

        # Summary
        print("\n" + "=" * 60)
        print("📊 BATCH PROCESSING SUMMARY")
        print("=" * 60)
        print(f"Total Processed: {len(tenders)}")
        print(f"✅ Successful: {success_count}")
        print(f"❌ Failed: {failed_count}")
        print("=" * 60 + "\n")

        # If not continuous mode, exit after one batch
        if not continuous:
            break

        # Wait before next iteration
        print(f"⏰ Waiting 30 minutes before next check...")
        print(
            f"   Next check at: {(datetime.now() + timedelta(minutes=30)).strftime('%H:%M:%S')}"
        )
        time.sleep(1800)  # 30 minutes
    """
    Fetch and process multiple tenders automatically.

    Args:
        batch_size: Number of tenders to process in one batch
        continuous: If True, run continuously checking every 30 minutes
    """
    from helpers.db_saver import fetch_unprocessed_tenders, save_tender_results
    import time

    iteration = 0

    while True:
        iteration += 1

        print("\n" + "=" * 60)
        if continuous:
            print(f"🔄 CONTINUOUS MONITORING MODE - Iteration #{iteration}")
        else:
            print("🔄 BATCH PROCESSING MODE")
        print("=" * 60)

        # Get total count first
        conn = db_connect()
        cursor = conn.cursor()

        # Count total unprocessed tenders
        cursor.execute(
            """
            SELECT COUNT(*) as count
            FROM gem_tenders 
            WHERE bid_number NOT IN (
                SELECT bid_no FROM tender_processing_results
            )
            AND items IS NOT NULL
            AND detail_url IS NOT NULL
        """
        )
        total_unprocessed = cursor.fetchone()[0]
        cursor.close()
        conn.close()

        print(f"\n📊 Total unprocessed tenders in database: {total_unprocessed:,}")
        print(f"📦 Fetching up to {batch_size:,} tender(s) for this batch...\n")

        # Fetch unprocessed tenders
        tenders = fetch_unprocessed_tenders(batch_size)

        if not tenders:
            if continuous:
                print("✅ No unprocessed tenders found!")
                print(f"⏰ Waiting 30 minutes before next check...")
                print(
                    f"   Next check at: {(datetime.now() + timedelta(minutes=30)).strftime('%H:%M:%S')}"
                )
                time.sleep(1800)  # 30 minutes = 1800 seconds
                continue
            else:
                print("✅ No unprocessed tenders found!")
                return

        print(f"📋 Found {len(tenders)} tender(s) to process\n")

        # Process each tender
        success_count = 0
        failed_count = 0
        skipped_count = 0

        for idx, tender in enumerate(tenders, 1):
            bid_number = tender["bid_number"]

            print("\n" + "=" * 60)
            print(f"📦 BATCH ITEM {idx}/{len(tenders)}")
            print("=" * 60)
            print(f"Bid Number: {bid_number}")
            print(f"Tender: {tender['items'][:80]}...")
            print("=" * 60 + "\n")

            try:
                # Process the tender
                process_single_tender(bid_number)
                success_count += 1

            except KeyboardInterrupt:
                print("\n\n⚠️  Batch processing interrupted by user")
                if continuous:
                    print("🛑 Stopping continuous monitoring...")
                return

            except Exception as e:
                print(f"\n❌ Error processing {bid_number}: {e}")
                failed_count += 1

                # Save error to database
                try:
                    save_tender_results(
                        bid_no=bid_number,
                        tender_title=tender.get("items", "Unknown"),
                        relevancy_check={"relevancy": "error", "reason": str(e)[:200]},
                        suggested_products=[],
                        deviation_tables={},
                        atc={},  # No ATC data for failed tenders
                        status="failed",
                    )
                    print(f"💾 Saved error status to database")
                except:
                    pass

                # Continue with next tender
                continue

        # Summary
        print("\n" + "=" * 60)
        print("📊 BATCH PROCESSING SUMMARY")
        print("=" * 60)
        print(f"Total Processed: {idx}/{len(tenders)}")
        print(f"✅ Successful: {success_count}")
        print(f"❌ Failed: {failed_count}")
        print(f"⏭️  Skipped: {skipped_count}")
        print("=" * 60 + "\n")

        # If not continuous mode, exit after one batch
        if not continuous:
            break

        # Wait before next iteration
        print(f"⏰ Waiting 30 minutes before next check...")
        print(
            f"   Next check at: {(datetime.now() + timedelta(minutes=30)).strftime('%H:%M:%S')}"
        )
        time.sleep(1800)  # 30 minutes
    """
    Fetch and process multiple tenders automatically.

    Args:
        batch_size: Number of tenders to process in one batch
    """
    from helpers.db_saver import fetch_unprocessed_tenders, save_tender_results

    print("\n" + "=" * 60)
    print("🔄 BATCH PROCESSING MODE")
    print("=" * 60)

    # Get total count first
    conn = db_connect()
    cursor = conn.cursor()

    # Count total unprocessed tenders
    cursor.execute(
        """
        SELECT COUNT(*) as count
        FROM gem_tenders 
        WHERE bid_number NOT IN (
            SELECT bid_no FROM tender_processing_results
        )
        AND items IS NOT NULL
        AND detail_url IS NOT NULL
    """
    )
    total_unprocessed = cursor.fetchone()[0]
    cursor.close()
    conn.close()

    print(f"\n📊 Total unprocessed tenders in database: {total_unprocessed:,}")
    print(f"📦 Fetching up to {batch_size:,} tender(s) for this batch...\n")

    # Fetch unprocessed tenders
    tenders = fetch_unprocessed_tenders(batch_size)

    if not tenders:
        print("✅ No unprocessed tenders found!")
        return

    print(f"📋 Found {len(tenders)} tender(s) to process\n")

    # Process each tender
    success_count = 0
    failed_count = 0
    skipped_count = 0

    for idx, tender in enumerate(tenders, 1):
        bid_number = tender["bid_number"]

        print("\n" + "=" * 60)
        print(f"📦 BATCH ITEM {idx}/{len(tenders)}")
        print("=" * 60)
        print(f"Bid Number: {bid_number}")
        print(f"Tender: {tender['items'][:80]}...")
        print("=" * 60 + "\n")

        try:
            # Process the tender
            process_single_tender(bid_number)
            success_count += 1

        except KeyboardInterrupt:
            print("\n\n⚠️  Batch processing interrupted by user")
            break

        except Exception as e:
            print(f"\n❌ Error processing {bid_number}: {e}")
            failed_count += 1

            # Save error to database
            try:
                save_tender_results(
                    bid_no=bid_number,
                    tender_title=tender.get("items", "Unknown"),
                    relevancy_check={"relevancy": "error", "reason": str(e)[:200]},
                    suggested_products=[],
                    deviation_tables={},
                    status="failed",
                )
                print(f"💾 Saved error status to database")
            except:
                pass

            # Continue with next tender
            continue

    # Summary
    print("\n" + "=" * 60)
    print("📊 BATCH PROCESSING SUMMARY")
    print("=" * 60)
    print(f"Total Processed: {idx}/{len(tenders)}")
    print(f"✅ Successful: {success_count}")
    print(f"❌ Failed: {failed_count}")
    print(f"⏭️  Skipped: {skipped_count}")
    print("=" * 60 + "\n")


# --------------------------------------------------------
# DASHBOARD API (Integrated)
# --------------------------------------------------------


def start_dashboard_api():
    """Start Flask API server for dashboard in a separate thread."""
    from flask import Flask, jsonify, send_file
    from flask_cors import CORS
    import threading

    app = Flask(__name__)
    CORS(app)

    @app.route("/relevancy")
    def serve_dashboard():
        """Serve the dashboard HTML file."""
        dashboard_path = os.path.join(os.path.dirname(__file__), "dashboard.html")
        return send_file(dashboard_path)

    @app.route("/api/stats")
    def get_stats():
        """Get processing statistics."""
        conn = db_connect()
        cursor = conn.cursor(dictionary=True)

        try:
            # Total tenders in gem_tenders
            cursor.execute("SELECT COUNT(*) as count FROM gem_tenders")
            total = cursor.fetchone()["count"]

            # Processed tenders
            cursor.execute(
                """
                SELECT COUNT(*) as count 
                FROM tender_processing_results 
                WHERE status IN ('completed', 'not_relevant')
            """
            )
            processed = cursor.fetchone()["count"]

            # Failed tenders
            cursor.execute(
                """
                SELECT COUNT(*) as count 
                FROM tender_processing_results 
                WHERE status = 'failed'
            """
            )
            failed = cursor.fetchone()["count"]

            # Pending tenders
            pending = total - processed - failed

            # Average processing time (estimate: 30 seconds per tender)
            avg_time_per_tender = 30

            # Recent logs (last 50 processed tenders)
            cursor.execute(
                """
                SELECT 
                    bid_no,
                    status,
                    processing_date,
                    JSON_EXTRACT(relevancy_check, '$.relevancy') as relevancy
                FROM tender_processing_results
                ORDER BY processing_date DESC
                LIMIT 50
            """
            )

            recent_results = cursor.fetchall()
            recent_logs = []

            for result in recent_results:
                timestamp = result["processing_date"].strftime("%H:%M:%S")
                bid_no = result["bid_no"]
                status = result["status"]

                if status == "completed":
                    log_type = "success"
                    message = f"✅ {bid_no} - Processed successfully"
                elif status == "not_relevant":
                    log_type = "warning"
                    message = f"⏭️  {bid_no} - Not relevant to Meril"
                elif status == "failed":
                    log_type = "error"
                    message = f"❌ {bid_no} - Processing failed"
                else:
                    log_type = "info"
                    message = f"ℹ️  {bid_no} - {status}"

                recent_logs.append(
                    {"timestamp": timestamp, "message": message, "type": log_type}
                )

            return jsonify(
                {
                    "total": total,
                    "processed": processed,
                    "pending": pending,
                    "failed": failed,
                    "avg_time_per_tender": avg_time_per_tender,
                    "recent_logs": recent_logs,
                }
            )

        finally:
            cursor.close()
            conn.close()

    # Run Flask in a separate thread
    def run_flask():
        app.run(host="0.0.0.0", port=7315, debug=False, use_reloader=False)

    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    print("\n" + "=" * 60)
    print("🌐 Dashboard API Server Started")
    print("=" * 60)
    print("Dashboard URL: http://localhost:7315/relevancy")
    print("API Endpoint: http://localhost:7315/api/stats")
    print("=" * 60 + "\n")


# --------------------------------------------------------
# ENTRY POINT
# --------------------------------------------------------

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("TENDER PDF EXTRACTOR - Technical Specs & ATC")
    print("=" * 60 + "\n")

    # Check for command-line arguments
    if len(sys.argv) > 1 and sys.argv[1] == "--prod":
        # Production mode: Continuous monitoring with dashboard
        print("🚀 PRODUCTION MODE: Continuous monitoring enabled")
        print("=" * 60)
        print("⏰ Will check for new tenders every 30 minutes")
        print("🔄 Press Ctrl+C to stop")
        print("=" * 60 + "\n")

        # Start dashboard API server
        start_dashboard_api()

        # Process all unprocessed tenders continuously
        process_batch_tenders(batch_size=999999, continuous=True)

    else:
        # Interactive mode: Mode selection
        print("Select Processing Mode:")
        print("1. Process Single Tender (manual bid number)")
        print("2. Process Batch Tenders (automatic)")
        print("3. Start Dashboard Only (monitoring)")
        print(
            "\nTip: Use 'python runSingle_simplified.py --prod' for continuous monitoring"
        )

        mode = input("\nEnter mode (1, 2, or 3, default=1): ").strip()

        if mode == "3":
            # Dashboard only mode
            print("\n🌐 Starting dashboard server...")
            start_dashboard_api()
            print("Dashboard is running. Press Ctrl+C to stop.")
            try:
                # Keep the script running
                import time

                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                print("\n\n👋 Dashboard stopped")

        elif mode == "2":
            # Batch processing mode
            batch_size_input = input("Enter batch size (default 20): ").strip()
            batch_size = int(batch_size_input) if batch_size_input.isdigit() else 20

            process_batch_tenders(batch_size)

        else:
            # Single tender mode (default)
            bid_number = input(
                "\nEnter Bid Number (e.g., GEM/2025/B/6970957): "
            ).strip()

            if not bid_number:
                print("❌ No bid number provided. Exiting.")
                sys.exit(1)

            # Process the tender
            process_single_tender(bid_number)

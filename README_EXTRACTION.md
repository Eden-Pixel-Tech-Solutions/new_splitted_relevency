# Tender PDF Extraction - Technical Specs & ATC

## Overview

This simplified workflow extracts **Technical Specifications** and **Buyer Added Bid Specific Terms and Conditions (ATC)** from tender PDFs without using OpenAI or relevancy models.

## Architecture

```
User Input (Bid Number)
    ↓
Database Query (gem_tenders)
    ↓
Extract PDF URL (Playwright)
    ↓
Download PDF
    ↓
Extract JSON (url_pdf_extraction.py)
    ↓
Filter Tech Specs & ATC (json_extractor.py)
    ↓
Display Results
```

## Files Created

### 1. `helpers/json_extractor.py`

**Functions:**
- `extract_technical_specifications(json_data)` - Extracts technical spec content from JSON
- `extract_atc_clauses(json_data)` - Extracts ATC clauses and text
- `extract_embedded_links(json_data)` - Categorizes PDF links (spec/atc/boq)
- `consolidate_tender_info(json_data, title)` - Combines all extracted data
- `load_and_extract_from_json(json_path, title)` - Main entry point

**Detection Strategy:**

**Technical Specifications:**
- Searches for keywords: "technical specification", "specification document", "technical parameters"
- Extracts context around these keywords
- Parses tables containing specification data

**ATC:**
- Searches for: "buyer added bid specific terms and conditions", "buyer added atc", "additional terms"
- Extracts text after keywords until section break
- Parses numbered clauses (1., 2., 3., etc.)

### 2. `runSingle_simplified.py`

Simplified scraper that:
1. Takes bid number as input
2. Fetches tender from database
3. Downloads PDF from GeM portal
4. Extracts JSON using existing `extractor/url_pdf_extraction.py`
5. Filters technical specs and ATC
6. Displays formatted results
7. Saves to `gem_tender_docs` table

## Usage

### Run the Simplified Scraper

```bash
python runSingle_simplified.py
```

**Input:** Bid number (e.g., `GEM/2025/B/6970957`)

**Output:**
```
=============================================================
EXTRACTION RESULTS
=============================================================

📄 Source File: GEM_2025_B_6970957.pdf
📖 Total Pages: 11

─────────────────────────────────────────────────────────────
📋 TECHNICAL SPECIFICATIONS
─────────────────────────────────────────────────────────────
[Page 5]
Technical Specifications
Specification Document | View File
BOQ Detail Document | View File
...

─────────────────────────────────────────────────────────────
📜 BUYER ADDED BID SPECIFIC TERMS AND CONDITIONS (ATC)
─────────────────────────────────────────────────────────────
Has ATC: ✅ Yes

ATC Text:
[Page 9]
Buyer Added Bid Specific ATC
Buyer Added text based ATC clauses
1. Latest GST returns i.e GST3B must be attached...
2. PAC Certificate for the reagents mentioned...

Individual ATC Clauses (2):
  1. Latest GST returns i.e GST3B must be attached for the preceding month i.e October or November 2025...
  2. PAC Certificate for the reagents mentioned in the bid must be attached...

─────────────────────────────────────────────────────────────
🔗 EMBEDDED LINKS
─────────────────────────────────────────────────────────────
Specification Links: 8
  - https://mkp.gem.gov.in/.../BoqDocument/.../minicap_2025-12-05.pdf
  - ...

ATC Links: 0

BOQ Links: 0

=============================================================
✅ Processing Complete!
=============================================================
```

### Test JSON Extractor Directly

```bash
python helpers/json_extractor.py
```

This will test with `OUTPUT/GEM_2025_B_6970957.json` if it exists.

## Database Tables

### `gem_tender_docs`

Stores PDF and JSON paths:

| Column | Type | Description |
|--------|------|-------------|
| bid_number | VARCHAR | Primary key |
| detail_url | TEXT | Tender detail page URL |
| pdf_url | TEXT | PDF download URL |
| pdf_path | TEXT | Local PDF file path |
| json_path | TEXT | Local JSON file path |

## Directory Structure

```
TenderSystem - Copy/
├── helpers/
│   ├── __init__.py
│   └── json_extractor.py          # NEW: JSON filtering
├── extractor/
│   └── url_pdf_extraction.py      # Existing PDF→JSON extractor
├── PDF/                            # Downloaded PDFs
│   └── GEM_2025_B_6970957.pdf
├── OUTPUT/                         # Extracted JSON files
│   └── GEM_2025_B_6970957.json
├── runSingle_simplified.py         # NEW: Simplified scraper
└── pdf_pipeline.py                 # Existing pipeline (reference)
```

## Next Steps

1. **Test with Real Tender:**
   ```bash
   python runSingle_simplified.py
   # Enter a bid number from your database
   ```

2. **Verify Extraction Quality:**
   - Check if technical specifications are correctly identified
   - Verify ATC clauses are extracted completely
   - Ensure embedded links are categorized properly

3. **Integration Options:**
   - Use extracted data for relevancy analysis (future)
   - Feed to OpenAI for intelligent processing (Phase 2)
   - Store structured data in database for search

## Troubleshooting

**Issue:** `Test file not found: OUTPUT/GEM_2025_B_6970957.json`
- **Solution:** Run `runSingle_simplified.py` first to generate JSON files

**Issue:** PDF download fails
- **Solution:** Check internet connection and GeM portal availability

**Issue:** JSON extraction fails
- **Solution:** Verify `extractor/url_pdf_extraction.py` is working correctly

## Differences from Original runSingle.py

| Feature | Original | Simplified |
|---------|----------|------------|
| Relevancy Models | ✅ ML + Keywords + Global | ❌ Removed |
| PDF Extraction | ❌ Not integrated | ✅ Integrated |
| Tech Specs | ❌ Not extracted | ✅ Extracted |
| ATC | ❌ Not extracted | ✅ Extracted |
| Output | Database only | Console + Database |
| Focus | Relevancy scoring | Content extraction |

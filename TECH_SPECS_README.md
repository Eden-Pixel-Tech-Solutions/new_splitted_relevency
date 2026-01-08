# Technical Specifications Extraction - Summary

## What It Does

Extracts **Technical Specifications** from GeM tender documents using two sources:

1. **GeM Catalogue** (Primary) - Detailed, structured specifications from `showCatalogue` links
2. **PDF Content** (Secondary) - Additional specs found in the PDF text

## Usage

```bash
python runSingle_simplified.py
```

**Input:** Bid number (e.g., `GEM/2025/B/6990934`)

**Output:**
```
============================================================
TECHNICAL SPECIFICATIONS EXTRACTION
============================================================

📄 Source File: GEM_2025_B_6990934.pdf
📖 Total Pages: 8

────────────────────────────────────────────────────────────
🌐 DETAILED TECHNICAL SPECIFICATIONS (from GeM Catalogue)
────────────────────────────────────────────────────────────
=== Catalogue values for 5 Part Automated Hematology Analyser (V2) ===

[PRODUCT INFORMATION]
  • Type of system offered: Closed system
  • Analysis principle: Laser based scatter analysis
  • Type of cell counting: 5 part WBC differential with Retics and NBRC enumeration capability

[WARRANTY]
  • Warranty in years: 3, 5 Or higher

────────────────────────────────────────────────────────────
📋 ADDITIONAL TECHNICAL SPECIFICATIONS (from PDF)
────────────────────────────────────────────────────────────
[Page 4 - Table]
/Specification | /Specification Name | /Bid Requirement (Allowed Values)
...

============================================================
✅ Processing Complete!
============================================================
```

## Files Created

- **`helpers/gem_catalogue_scraper.py`** - Scrapes GeM catalogue pages
- **`helpers/json_extractor.py`** - Extracts specs from PDF JSON
- **`runSingle_simplified.py`** - Main extraction script

## How It Works

```mermaid
graph TD
    A[User enters Bid Number] --> B[Fetch from Database]
    B --> C[Download PDF]
    C --> D[Extract JSON from PDF]
    D --> E[Find showCatalogue Links]
    E --> F[Scrape GeM Catalogue]
    F --> G[Extract PDF Specs]
    G --> H[Display Combined Results]
```

## Database

Saves to `gem_tender_docs` table:
- `bid_number`
- `detail_url`
- `pdf_url`
- `pdf_path`
- `json_path`

## Next Steps

To integrate with relevancy analysis:
1. Combine catalogue specs + PDF specs into single text
2. Pass to existing relevancy models in `runSingle.py`
3. Use enhanced text for better product matching

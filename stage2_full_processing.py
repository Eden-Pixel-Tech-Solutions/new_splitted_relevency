#!/usr/bin/env python3
"""
Stage 2: Full Processing for Relevant Tenders

This script:
1. Fetches tenders marked as "relevant" from tender_processing_results
2. Does full processing:
   - PDF extraction
   - JSON analysis
   - GeM catalogue scraping
   - ATC extraction
   - Product matching
   - Deviation analysis
3. Updates status to "completed" when done
"""

import os
import sys
import mysql.connector
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# Add helpers to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "helpers"))

# Import the full processing function from runSingle_simplified
# We'll use everything AFTER the relevancy check
from runSingle_simplified import (
    extract_pdf_url,
    download_pdf,
    extract_json_from_pdf,
    extract_item_category_from_json,
    load_and_extract_from_json,
    find_and_download_atc,
    extract_atc_specs_with_gpt,
    extract_catalogue_links_from_json,
    scrape_catalogue_specs,
    split_items_with_gpt,
    predict_department,
    load_analyser_products,
    find_matching_products,
    analyze_deviations,
    save_deviation_report,
    merge_specs,
    save_to_database,
    db_connect,
    safe_name,
)
from db_saver import save_tender_results
import json
import re


def fetch_relevant_tenders(batch_size: int = 100):
    """
    Fetch tenders marked as 'relevant' that haven't been fully processed yet.

    Returns:
        List of dicts with bid_no, tender_title, detail_url
    """
    conn = db_connect()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT 
                tpr.bid_no,
                tpr.tender_title,
                gt.detail_url
            FROM tender_processing_results tpr
            JOIN gem_tenders gt ON tpr.bid_no = gt.bid_number
            WHERE tpr.status = 'relevant'
            LIMIT %s
        """,
            (batch_size,),
        )

        return cursor.fetchall()

    finally:
        cursor.close()
        conn.close()


def process_relevant_tender(bid_number: str, tender_title: str, detail_url: str):
    """
    Full processing for a relevant tender (everything after relevancy check).
    """
    print(f"\n{'='*60}")
    print(f"Processing Tender: {bid_number}")
    print(f"{'='*60}\n")

    try:
        # Step 1: Extract PDF URL
        print(f"🔍 Extracting PDF URL from: {detail_url}")
        pdf_url = extract_pdf_url(detail_url)
        if not pdf_url:
            raise Exception("No PDF URL found")
        print(f"✅ PDF URL: {pdf_url}")

        # Step 2: Download PDF
        pdf_path = download_pdf(pdf_url, bid_number)
        if not pdf_path:
            raise Exception("Failed to download PDF")

        # Step 3: Extract JSON from PDF
        json_path = extract_json_from_pdf(pdf_path, bid_number)
        if not json_path:
            raise Exception("Failed to extract JSON from PDF")

        # Step 4: Analyze JSON
        print(f"\n🔍 Analyzing JSON content...")
        item_category_from_json = extract_item_category_from_json(json_path)

        if item_category_from_json:
            print(f"✅ Item Category from JSON: {item_category_from_json[:100]}...")
            raw_items_text = item_category_from_json
        else:
            print(f"⚠️  Using database items field as fallback")
            raw_items_text = tender_title

        result = load_and_extract_from_json(json_path, raw_items_text)
        if not result:
            raise Exception("Failed to load and analyze JSON")

        # Step 5: Scrape GeM catalogue
        print(f"\n🌐 Fetching detailed technical specifications from GeM catalogue...")
        with open(json_path, "r", encoding="utf-8") as f:
            json_data = json.load(f)

        # Step 6: ATC Processing
        print("\n📎 Checking for ATC document...")
        atc_pdf_path = find_and_download_atc(json_data, bid_number)
        atc_specs = None

        if atc_pdf_path:
            print("🧠 Extracting ATC specs using GPT...")
            atc_specs = extract_atc_specs_with_gpt(atc_pdf_path)
            print("✅ ATC Specs Extracted:")
            print(json.dumps(atc_specs, indent=2))

        # Step 7: Catalogue scraping
        catalogue_links = extract_catalogue_links_from_json(json_data)
        all_catalogue_specs = []

        if catalogue_links:
            print(f"   Found {len(catalogue_links)} catalogue link(s)")
            for idx, link in enumerate(catalogue_links, 1):
                print(f"   Scraping {idx}/{len(catalogue_links)}: {link[:80]}...")
                specs = scrape_catalogue_specs(link)
                if specs:
                    all_catalogue_specs.append(specs)
                    print(f"   ✅ Successfully scraped {specs['rows']} specifications")

        # Step 8: Parse items with GPT
        print(f"\n🤖 Using GPT-4 to parse tender items...")
        tender_items = split_items_with_gpt(raw_items_text)
        print(f"🧾 Found {len(tender_items)} individual item(s) in tender")

        # Step 9: Product matching and deviation analysis
        print(f"\n🔍 Processing items for product matching...")

        suggested_products_list = []
        deviation_tables_dict = {}
        spec_index = 0

        for idx, item in enumerate(tender_items, 1):
            print(f"\n{'─'*60}")
            print(f"🧪 ITEM {idx}: {item}")
            print(f"{'─'*60}")

            # Predict department
            dept = predict_department(item)
            if not dept:
                print("   🚫 Item not in our domain → skipped")
                spec_index += 1
                continue

            # Load appropriate product database
            if dept == "analyser":
                products = load_analyser_products()
            elif dept == "endo":
                with open("endo_normalized.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            elif dept == "rapid_elisa":
                with open("rapid_elisa.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            elif dept == "systempacks":
                with open("system_packs.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            elif dept == "reagents":
                with open("reagents.json", "r", encoding="utf-8") as f:
                    products = json.load(f)
            else:
                print(f"   ⚠️  Unknown department: {dept}")
                spec_index += 1
                continue

            if not products:
                print("   ⚠️  Failed to load product database")
                spec_index += 1
                continue

            print(f"   ✅ Loaded {len(products)} products from {dept}.json")

            # Prepare tech specs
            pdf_specs = result.get("technical_specs_dict", {})
            catalogue_specs_dict = {}

            item_catalogue_spec = None
            if all_catalogue_specs and len(all_catalogue_specs) > 1:
                if spec_index < len(all_catalogue_specs):
                    item_catalogue_spec = all_catalogue_specs[spec_index]
            else:
                item_catalogue_spec = (
                    all_catalogue_specs[0] if all_catalogue_specs else None
                )

            if item_catalogue_spec and item_catalogue_spec.get("data"):
                for spec in item_catalogue_spec["data"]:
                    catalogue_specs_dict[spec["specification"]] = spec["allowed_values"]

            tech_specs_for_matching = merge_specs(
                pdf_specs, catalogue_specs_dict, atc_specs
            )
            spec_index += 1

            # Find matches
            matches = find_matching_products(
                tender_category=item,
                technical_specs=tech_specs_for_matching,
                products=products,
                department=dept,
                top_k=1,
                min_score=0.3,
            )

            if not matches:
                print("   ❌ No product matched → item skipped")
                continue

            top_match = matches[0]
            product = top_match["product"]

            print(f"   ✅ Matched Product: {product.get('instrument_name')}")
            print(f"   📊 Score: {top_match['combined_score']:.2%}")

            # Generate deviation
            print(f"\n   📊 Generating deviation analysis...")
            deviation_report = analyze_deviations(
                tender_specs=tech_specs_for_matching,
                product=product,
                match_score=top_match.get("combined_score", 0),
                department=dept,
            )

            # Save deviation report
            safe_bid = re.sub(r"[^A-Za-z0-9_-]", "_", bid_number)
            safe_item = re.sub(r"[^A-Za-z0-9_-]", "_", item[:30])
            report_path = os.path.join(
                "OUTPUT", f"{safe_bid}_{safe_item}_deviation.json"
            )
            save_deviation_report(deviation_report, report_path)

            print(f"   ✅ Deviation report saved: {os.path.basename(report_path)}")

            # Collect results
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

        # Step 10: Save results to database
        print(f"\n{'='*60}")
        print("✅ Processing Complete!")
        print(f"{'='*60}\n")

        atc_data = {
            "technical_specs": result.get("technical_specs", []),
            "atc": result.get("atc", []),
        }

        # Update status to "completed"
        save_tender_results(
            bid_no=bid_number,
            tender_title=tender_title,
            relevancy_check={
                "relevancy": "yes",
                "reason": "Marked as relevant in Stage 1",
            },
            suggested_products=suggested_products_list,
            deviation_tables=deviation_tables_dict,
            atc=atc_data,
            status="completed",
        )

        save_to_database(bid_number, detail_url, pdf_url, pdf_path, json_path, result)

        # Cleanup
        print("\n🗑️  Cleaning up temporary files...")
        deleted_count = 0

        if pdf_path and os.path.exists(pdf_path):
            os.remove(pdf_path)
            print(f"   ✅ Deleted PDF: {os.path.basename(pdf_path)}")
            deleted_count += 1

        output_dir = os.path.join(os.path.dirname(__file__), "OUTPUT")
        if os.path.exists(output_dir):
            safe_bid = re.sub(r"[^A-Za-z0-9_-]", "_", bid_number)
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

        return {"bid_no": bid_number, "status": "completed"}

    except Exception as e:
        print(f"\n❌ Error processing {bid_number}: {e}")

        # Save error status
        save_tender_results(
            bid_no=bid_number,
            tender_title=tender_title,
            relevancy_check={
                "relevancy": "yes",
                "reason": "Marked as relevant in Stage 1",
            },
            suggested_products=[],
            deviation_tables={},
            atc={},
            status="failed",
        )

        return {"bid_no": bid_number, "status": "failed", "error": str(e)}


def process_batch_relevant(batch_size: int = 100, max_workers: int = 10):
    """
    Process a batch of relevant tenders with parallel workers.

    Args:
        batch_size: Number of tenders to fetch
        max_workers: Number of parallel workers
    """
    print("\n" + "=" * 60)
    print("🚀 STAGE 2: FULL PROCESSING")
    print("=" * 60)
    print(f"⚙️  Using {max_workers} parallel workers")
    print("=" * 60)

    # Fetch relevant tenders
    tenders = fetch_relevant_tenders(batch_size)

    if not tenders:
        print("\n✅ No relevant tenders to process!")
        return

    print(f"\n📋 Found {len(tenders)} relevant tender(s) to process")
    print(f"🚀 Starting parallel processing...\n")

    # Counters
    completed_count = 0
    failed_count = 0

    # Thread-safe printing
    progress_lock = threading.Lock()

    def process_with_lock(tender, idx, total):
        """Thread-safe wrapper."""
        result = process_relevant_tender(
            tender["bid_no"], tender["tender_title"], tender["detail_url"]
        )

        with progress_lock:
            print(
                f"\n[{idx}/{total}] Completed: {result['bid_no']} → {result['status']}"
            )

        return result

    # Process in parallel
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_tender = {
            executor.submit(process_with_lock, tender, idx, len(tenders)): tender
            for idx, tender in enumerate(tenders, 1)
        }

        for future in as_completed(future_to_tender):
            result = future.result()

            if result["status"] == "completed":
                completed_count += 1
            else:
                failed_count += 1

    # Summary
    print("\n" + "=" * 60)
    print("📊 FULL PROCESSING SUMMARY")
    print("=" * 60)
    print(f"Total Processed: {len(tenders)}")
    print(f"✅ Completed: {completed_count}")
    print(f"❌ Failed: {failed_count}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    import argparse
    from datetime import datetime, timedelta

    parser = argparse.ArgumentParser(description="Stage 2: Full Processing")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of tenders to process (ignored in --prod mode)",
    )
    parser.add_argument(
        "--workers", type=int, default=10, help="Number of parallel workers"
    )
    parser.add_argument(
        "--prod",
        action="store_true",
        help="Production mode: continuous monitoring every 10 minutes",
    )

    args = parser.parse_args()

    if args.prod:
        # Production mode: continuous monitoring
        print("\n" + "=" * 60)
        print("🚀 STAGE 2: PRODUCTION MODE")
        print("=" * 60)
        print("⏰ Checking for relevant tenders every 10 minutes")
        print("📦 Processing ALL relevant tenders (no batch limit)")
        print("🔄 Press Ctrl+C to stop")
        print("=" * 60 + "\n")

        iteration = 0

        while True:
            iteration += 1

            print(f"\n{'='*60}")
            print(
                f"🔄 ITERATION #{iteration} - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
            print(f"{'='*60}")

            # Process ALL relevant tenders (batch_size = 999999)
            process_batch_relevant(batch_size=999999, max_workers=args.workers)

            # Wait 10 minutes before next check
            next_check = datetime.now() + timedelta(minutes=10)
            print(f"\n⏰ Waiting 10 minutes...")
            print(f"   Next check at: {next_check.strftime('%H:%M:%S')}")

            try:
                import time

                time.sleep(600)  # 10 minutes = 600 seconds
            except KeyboardInterrupt:
                print("\n\n⚠️  Production monitoring stopped by user")
                break
    else:
        # Single run mode
        process_batch_relevant(batch_size=args.batch_size, max_workers=args.workers)

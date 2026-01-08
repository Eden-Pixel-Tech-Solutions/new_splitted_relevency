#!/usr/bin/env python3
"""
Stage 1: Relevancy Check Only

This script:
1. Fetches tender details from database
2. Checks relevancy using GPT
3. Saves status as "relevant" or "not_relevant" in tender_processing_results
4. If GPT returns "doubt", marks as "relevant" (to be safe)
"""

import os
import sys
import mysql.connector
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# Add helpers to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "helpers"))
from gpt_relevancy_checker import check_tender_relevancy
from db_saver import save_tender_results

# Database config
DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "",
    "database": "tender_automation_with_ai",
}


def db_connect():
    """Connect to database."""
    return mysql.connector.connect(**DB_CONFIG)


def check_single_tender_relevancy(bid_number: str, tender_title: str) -> dict:
    """
    Check relevancy of a single tender and save to database.

    Returns:
        dict with bid_no, status, relevancy, reason
    """
    try:
        print(f"\n{'='*60}")
        print(f"🔍 CHECKING: {bid_number}")
        print(f"{'='*60}")
        print(f"📋 Tender: {tender_title[:80]}...")

        # Check relevancy with GPT
        relevancy_result = check_tender_relevancy(tender_title, use_gpt4=False)

        print(f"\n🤖 GPT Relevancy Check:")
        print(f"   Result: {relevancy_result['relevancy'].upper()}")
        print(f"   Reason: {relevancy_result['reason']}")

        # Determine status: "relevant" or "not_relevant"
        # If "doubt", mark as "relevant" to be safe
        if relevancy_result["relevancy"] in ["yes", "doubt"]:
            status = "relevant"
            print(f"\n✅ MARKED AS RELEVANT")
        else:
            status = "not_relevant"
            print(f"\n❌ MARKED AS NOT RELEVANT")

        # Save to database
        save_tender_results(
            bid_no=bid_number,
            tender_title=tender_title,
            relevancy_check=relevancy_result,
            suggested_products=[],
            deviation_tables={},
            atc={},
            status=status,
        )

        print(f"💾 Saved to database with status: {status}")

        return {
            "bid_no": bid_number,
            "status": status,
            "relevancy": relevancy_result["relevancy"],
            "reason": relevancy_result["reason"],
        }

    except Exception as e:
        print(f"❌ Error checking {bid_number}: {e}")
        return {
            "bid_no": bid_number,
            "status": "error",
            "relevancy": "error",
            "reason": str(e),
        }


def fetch_unchecked_tenders(batch_size: int = 100):
    """
    Fetch tenders that haven't been checked for relevancy yet.

    Returns:
        List of dicts with bid_number and items
    """
    conn = db_connect()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT bid_number, items
            FROM gem_tenders
            WHERE bid_number NOT IN (
                SELECT bid_no FROM tender_processing_results
            )
            AND items IS NOT NULL
            AND detail_url IS NOT NULL
            LIMIT %s
        """,
            (batch_size,),
        )

        return cursor.fetchall()

    finally:
        cursor.close()
        conn.close()


def process_batch_relevancy(batch_size: int = 100, max_workers: int = 10):
    """
    Process a batch of tenders for relevancy checking with parallel workers.

    Args:
        batch_size: Number of tenders to fetch
        max_workers: Number of parallel workers
    """
    print("\n" + "=" * 60)
    print("🔍 STAGE 1: RELEVANCY CHECK")
    print("=" * 60)
    print(f"⚙️  Using {max_workers} parallel workers")
    print("=" * 60)

    # Fetch unchecked tenders
    tenders = fetch_unchecked_tenders(batch_size)

    if not tenders:
        print("\n✅ No unchecked tenders found!")
        return

    print(f"\n📋 Found {len(tenders)} tender(s) to check")
    print(f"🚀 Starting parallel relevancy checking...\n")

    # Counters
    relevant_count = 0
    not_relevant_count = 0
    error_count = 0

    # Thread-safe printing
    progress_lock = threading.Lock()

    def check_with_lock(tender, idx, total):
        """Thread-safe wrapper."""
        result = check_single_tender_relevancy(tender["bid_number"], tender["items"])

        with progress_lock:
            print(
                f"\n[{idx}/{total}] Completed: {result['bid_no']} → {result['status']}"
            )

        return result

    # Process in parallel
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_tender = {
            executor.submit(check_with_lock, tender, idx, len(tenders)): tender
            for idx, tender in enumerate(tenders, 1)
        }

        for future in as_completed(future_to_tender):
            result = future.result()

            if result["status"] == "relevant":
                relevant_count += 1
            elif result["status"] == "not_relevant":
                not_relevant_count += 1
            else:
                error_count += 1

    # Summary
    print("\n" + "=" * 60)
    print("📊 RELEVANCY CHECK SUMMARY")
    print("=" * 60)
    print(f"Total Checked: {len(tenders)}")
    print(f"✅ Relevant: {relevant_count}")
    print(f"❌ Not Relevant: {not_relevant_count}")
    print(f"⚠️  Errors: {error_count}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    import argparse
    from datetime import datetime, timedelta

    parser = argparse.ArgumentParser(description="Stage 1: Relevancy Check")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of tenders to check (ignored in --prod mode)",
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
        print("🚀 STAGE 1: PRODUCTION MODE")
        print("=" * 60)
        print("⏰ Checking for new tenders every 10 minutes")
        print("📦 Processing ALL unchecked tenders (no batch limit)")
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

            # Process ALL unchecked tenders (batch_size = 999999)
            process_batch_relevancy(batch_size=999999, max_workers=args.workers)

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
        process_batch_relevancy(batch_size=args.batch_size, max_workers=args.workers)

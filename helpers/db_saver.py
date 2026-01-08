"""
Database helper for saving tender processing results.

Saves tender results to tender_processing_results table with one row per bid.
"""

import json
import mysql.connector
from typing import Dict, List, Optional
import os


def get_db_connection():
    """Get database connection using environment variables."""
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv(
            "DB_NAME", "tender_automation_with_ai"
        ),  # Fixed database name
    )


def create_results_table():
    """
    Create tender_processing_results table if it doesn't exist.

    Table stores one row per bid with all suggested products and deviation tables.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    create_table_sql = """
    CREATE TABLE IF NOT EXISTS tender_processing_results (
        id INT AUTO_INCREMENT PRIMARY KEY,
        bid_no VARCHAR(100) UNIQUE NOT NULL,
        tender_title TEXT,
        relevancy_check JSON,
        suggested_products JSON,
        deviation_tables JSON,
        atc JSON DEFAULT NULL,
        processing_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        status VARCHAR(50) DEFAULT 'completed',
        INDEX idx_bid_no (bid_no),
        INDEX idx_processing_date (processing_date)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """

    try:
        cursor.execute(create_table_sql)

        # Ensure atc column allows NULL (for existing tables)
        try:
            cursor.execute(
                """
                ALTER TABLE tender_processing_results 
                MODIFY COLUMN atc JSON DEFAULT NULL
            """
            )
        except:
            pass  # Column might not exist yet or already correct

        conn.commit()
        print("✅ Table 'tender_processing_results' ready")
    except Exception as e:
        print(f"⚠️  Error creating table: {e}")
    finally:
        cursor.close()
        conn.close()


def save_tender_results(
    bid_no: str,
    tender_title: str,
    relevancy_check: Dict,
    suggested_products: List[Dict],
    deviation_tables: Dict,
    atc: Dict = None,
    status: str = "completed",
) -> bool:
    """
    Save tender processing results to database.

    Args:
        bid_no: Tender bid number (e.g., GEM/2025/B/6810687)
        tender_title: Tender title/description
        relevancy_check: GPT relevancy result {"relevancy": "yes/no/doubt", "reason": "..."}
        suggested_products: List of dicts with item_category, suggested_product_code, etc.
        deviation_tables: Dict with deviation tables for each item {"item_1": [...], "item_2": [...]}
        atc: Dict with technical specifications and ATC data from PDF
        status: Processing status (completed, failed, skipped, not_relevant)

    Returns:
        True if saved successfully, False otherwise

    Example:
        save_tender_results(
            bid_no="GEM/2025/B/6810687",
            tender_title="Hematology Analyzer Reagents",
            relevancy_check={"relevancy": "yes", "reason": "Matches reagents portfolio"},
            suggested_products=[
                {
                    "item_category": "Hematology Analyzer Reagents",
                    "suggested_product_code": "BC3BDT-01",
                    "suggested_product_name": "BC3 Diluent",
                    "department": "reagents",
                    "match_score": 79.2
                }
            ],
            deviation_tables={
                "item_1": [{"specification": "...", "status": "Complied"}]
            },
            atc={
                "technical_specs": [...],
                "atc_data": [...]
            }
        )
    """
    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Convert Python dicts to JSON strings
        relevancy_json = json.dumps(relevancy_check)
        products_json = json.dumps(suggested_products)
        deviation_json = json.dumps(deviation_tables)
        atc_json = json.dumps(atc) if atc else None

        # UPSERT query (insert or update if bid_no exists)
        upsert_sql = """
        INSERT INTO tender_processing_results 
            (bid_no, tender_title, relevancy_check, suggested_products, deviation_tables, atc, status)
        VALUES 
            (%s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            tender_title = VALUES(tender_title),
            relevancy_check = VALUES(relevancy_check),
            suggested_products = VALUES(suggested_products),
            deviation_tables = VALUES(deviation_tables),
            atc = VALUES(atc),
            status = VALUES(status),
            updated_at = CURRENT_TIMESTAMP
        """

        cursor.execute(
            upsert_sql,
            (
                bid_no,
                tender_title,
                relevancy_json,
                products_json,
                deviation_json,
                atc_json,
                status,
            ),
        )

        conn.commit()
        print(f"\n✅ Saved results to database: {bid_no}")
        return True

    except Exception as e:
        print(f"\n❌ Failed to save results to database: {e}")
        if conn:
            conn.rollback()
        return False

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
    """
    Save tender processing results to database.

    Args:
        bid_no: Tender bid number (e.g., GEM/2025/B/6810687)
        tender_title: Tender title/description
        relevancy_check: GPT relevancy result {"relevancy": "yes/no/doubt", "reason": "..."}
        suggested_products: List of dicts with item_category, suggested_product_code, etc.
        deviation_tables: Dict with deviation tables for each item {"item_1": [...], "item_2": [...]}
        status: Processing status (completed, failed, skipped)

    Returns:
        True if saved successfully, False otherwise

    Example:
        save_tender_results(
            bid_no="GEM/2025/B/6810687",
            tender_title="Hematology Analyzer Reagents",
            relevancy_check={"relevancy": "yes", "reason": "Matches reagents portfolio"},
            suggested_products=[
                {
                    "item_category": "Hematology Analyzer Reagents",
                    "suggested_product_code": "BC3BDT-01",
                    "suggested_product_name": "BC3 Diluent",
                    "department": "reagents",
                    "match_score": 79.2
                }
            ],
            deviation_tables={
                "item_1": [{"specification": "...", "status": "Complied"}]
            }
        )
    """
    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Convert Python dicts to JSON strings
        relevancy_json = json.dumps(relevancy_check)
        products_json = json.dumps(suggested_products)
        deviation_json = json.dumps(deviation_tables)

        # UPSERT query (insert or update if bid_no exists)
        upsert_sql = """
        INSERT INTO tender_processing_results 
            (bid_no, tender_title, relevancy_check, suggested_products, deviation_tables, status)
        VALUES 
            (%s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            tender_title = VALUES(tender_title),
            relevancy_check = VALUES(relevancy_check),
            suggested_products = VALUES(suggested_products),
            deviation_tables = VALUES(deviation_tables),
            status = VALUES(status),
            updated_at = CURRENT_TIMESTAMP
        """

        cursor.execute(
            upsert_sql,
            (
                bid_no,
                tender_title,
                relevancy_json,
                products_json,
                deviation_json,
                status,
            ),
        )

        conn.commit()
        print(f"\n✅ Saved results to database: {bid_no}")
        return True

    except Exception as e:
        print(f"\n❌ Failed to save results to database: {e}")
        if conn:
            conn.rollback()
        return False

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def get_tender_results(bid_no: str) -> Optional[Dict]:
    """
    Retrieve tender processing results from database.

    Args:
        bid_no: Tender bid number

    Returns:
        Dict with results or None if not found
    """
    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        query = "SELECT * FROM tender_processing_results WHERE bid_no = %s"
        cursor.execute(query, (bid_no,))

        result = cursor.fetchone()

        if result:
            # Parse JSON fields
            result["relevancy_check"] = json.loads(result["relevancy_check"])
            result["suggested_products"] = json.loads(result["suggested_products"])
            result["deviation_tables"] = json.loads(result["deviation_tables"])

        return result

    except Exception as e:
        print(f"❌ Error retrieving results: {e}")
        return None

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def fetch_unprocessed_tenders(limit=20):
    """
    Fetch tenders that haven't been processed yet.

    Args:
        limit: Maximum number of tenders to fetch

    Returns:
        List of tender dictionaries with bid_number, items, detail_url
    """
    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Query to get unprocessed tenders
        query = """
        SELECT bid_number, items, detail_url 
        FROM gem_tenders 
        WHERE bid_number NOT IN (
            SELECT bid_no FROM tender_processing_results
        )
        AND items IS NOT NULL
        AND detail_url IS NOT NULL
        ORDER BY created_at DESC
        LIMIT %s
        """

        cursor.execute(query, (limit,))
        tenders = cursor.fetchall()

        return tenders

    except Exception as e:
        print(f"❌ Error fetching unprocessed tenders: {e}")
        return []

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# Initialize table on import
if __name__ != "__main__":
    try:
        create_results_table()
    except:
        pass  # Silently fail if DB not available


# Test function
if __name__ == "__main__":
    print("Testing Database Saver\n" + "=" * 60)

    # Create table
    create_results_table()

    # Test save
    test_result = save_tender_results(
        bid_no="GEM/2025/B/TEST001",
        tender_title="Test Tender - Hematology Reagents",
        relevancy_check={"relevancy": "yes", "reason": "Matches reagents portfolio"},
        suggested_products=[
            {
                "item_category": "Hematology Analyzer Reagents",
                "suggested_product_code": "BC3BDT-01",
                "suggested_product_name": "BC3 Diluent",
                "department": "reagents",
                "match_score": 79.2,
            }
        ],
        deviation_tables={
            "item_1": [{"specification": "Test Parameter", "status": "Complied"}]
        },
    )

    print(f"\nSave result: {test_result}")

    # Test retrieve
    print("\nRetrieving saved results...")
    retrieved = get_tender_results("GEM/2025/B/TEST001")

    if retrieved:
        print(f"\n✅ Retrieved: {retrieved['bid_no']}")
        print(f"   Products: {len(retrieved['suggested_products'])} items")
        print(f"   Status: {retrieved['status']}")

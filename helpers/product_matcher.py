#!/usr/bin/env python3
"""
product_matcher.py

Stage-1 deterministic product matching.
Used BEFORE LLM ranking.

Responsibilities:
1. Filter clearly irrelevant products (HARD guards)
2. Score category + technical intent
3. Produce shortlist for LLM / compliance
"""

import json
import re
from typing import List, Dict
from difflib import SequenceMatcher


# -------------------------------------------------
# LOAD PRODUCTS
# -------------------------------------------------


def load_products(department: str = "analyser") -> List[Dict]:
    """
    Load products from appropriate database based on department.

    Args:
        department: "analyser", "endo", "rapid_elisa", "systempacks", or "reagents"

    Returns:
        List of product dictionaries
    """
    if department == "endo":
        json_path = "endo_normalized.json"
    elif department == "rapid_elisa":
        json_path = "rapid_elisa.json"
    elif department == "systempacks":
        json_path = "system_packs.json"
    elif department == "reagents":
        json_path = "reagents.json"
    else:  # analyser
        json_path = "analyser.json"

    try:
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"❌ Error loading {json_path}: {e}")
        return []


# Backward compatibility
def load_analyser_products(json_path: str = "analyser.json") -> List[Dict]:
    """Load products from analyser.json."""
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"❌ Error loading analyser.json: {e}")
        return []


# -------------------------------------------------
# TEXT UTILITIES
# -------------------------------------------------

STOP_WORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "but",
    "in",
    "on",
    "at",
    "to",
    "for",
    "of",
    "with",
    "by",
    "shall",
    "should",
    "must",
}


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text).lower().strip())


def extract_keywords(text: str) -> List[str]:
    words = re.findall(r"\b\w+\b", normalize_text(text))
    return [w for w in words if w not in STOP_WORDS and len(w) > 2]


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


# -------------------------------------------------
# CATEGORY MATCHING (WITH HARD GUARDS)
# -------------------------------------------------


def _score_single_product_category(
    tender_category: str, product: Dict, department: str = "analyser"
) -> float:
    """
    Category relevance score (0–1) for a single product.
    HARD domain guards included.
    """
    tender_text = tender_category.lower()

    # Get product type based on department
    if department == "endo":
        product_type = str(product.get("category", "")).lower()
        type_field = "category"
    else:  # analyser
        product_type = str(product.get("type", "")).lower()
        type_field = "type"

    # -------- HARD DOMAIN GUARDS (analyser only) --------
    if department == "analyser":
        if "hematology" in tender_text and "hematology" not in product_type:
            return 0.0

        if "biochemistry" in tender_text and "biochemistry" not in product_type:
            return 0.0

        if "electrolyte" in tender_text and "electrolyte" not in product_type:
            return 0.0

        if "coagulation" in tender_text and "coagulation" not in product_type:
            return 0.0
    # -----------------------------------

    scores = []

    # Check relevant fields based on department
    if department == "endo":
        fields = (type_field, "product_name", "description")
    else:
        fields = (type_field, "segment", "instrument_name")

    for field in fields:
        value = product.get(field)
        if value:
            scores.append(similarity(tender_category, value))

    # Keyword overlap boost
    tender_keywords = set(extract_keywords(tender_category))

    if department == "endo":
        product_text = normalize_text(
            f"{product.get('category','')} "
            f"{product.get('product_name','')} "
            f"{product.get('description','')}"
        )
    elif department == "rapid_elisa":
        product_text = normalize_text(
            f"{product.get('category','')} "
            f"{product.get('test_type','')} "
            f"{product.get('product_name','')} "
            f"{product.get('technology','')} "
            f"{product.get('analyte','')} "
            f"{product.get('description','')} "
            f"{product.get('field_1','')} "
            f"{product.get('field_2','')}"
        )
    elif department == "systempacks":
        product_text = normalize_text(
            f"{product.get('category','')} "
            f"{product.get('product_name','')} "
            f"{product.get('product_code','')} "
            f"{product.get('pack_size','')}"
        )
    elif department == "reagents":
        product_text = normalize_text(
            f"{product.get('category','')} "
            f"{product.get('sub_category','')} "
            f"{product.get('product_name','')} "
            f"{product.get('product_code','')} "
            f"{product.get('pack_size','')}"
        )
    else:
        product_text = normalize_text(
            f"{product.get('type','')} "
            f"{product.get('segment','')} "
            f"{product.get('instrument_name','')}"
        )

    overlap = sum(1 for k in tender_keywords if k in product_text)
    keyword_score = overlap / max(len(tender_keywords), 1)

    return max(scores + [keyword_score * 0.9])


# -------------------------------------------------
# TECHNICAL SPEC MATCHING (INTENT-BASED)
# -------------------------------------------------


def value_to_text(value) -> str:
    if isinstance(value, list):
        return " ".join(map(str, value))
    if isinstance(value, dict):
        return " ".join(map(str, value.values()))
    return str(value)


def match_technical_specs(tender_specs: Dict, product: Dict) -> float:
    """
    Intent-based technical spec matching (0–1)

    Rules:
    - Missing specs ≠ rejection
    - Only evaluates meaningful product specs
    """

    product_specs = product.get("technical_specifications", {})

    if not product_specs or not tender_specs:
        return 0.15  # neutral baseline (NOT rejection)

    tender_text = normalize_text(json.dumps(tender_specs))
    matched = 0
    evaluated = 0

    for key, value in product_specs.items():
        if not value:
            continue

        evaluated += 1
        value_text = normalize_text(value_to_text(value))

        # Direct match
        if value_text and value_text in tender_text:
            matched += 1
            continue

        # Intent-based partial match
        keywords = extract_keywords(value_text)
        if keywords:
            hits = sum(1 for k in keywords if k in tender_text)
            if hits / len(keywords) >= 0.5:
                matched += 1

    return matched / evaluated if evaluated else 0.0


# -------------------------------------------------
# MAIN MATCH FUNCTION
# -------------------------------------------------


def find_matching_products(
    tender_category: str,
    technical_specs: Dict,
    products: List[Dict],
    department: str = "analyser",  # NEW parameter
    top_k: int = 5,
    min_score: float = 0.25,  # relaxed for multi-item tenders
) -> List[Dict]:
    """
    Deterministic pre-filter matching.
    Produces shortlist only.

    For reagents department: Also checks for sub_category matches
    (e.g., "Haematology Analyzer Reagents" matches all sub_category="Hematology" products)
    """

    # Special handling for reagents department - check for sub_category matches
    if department == "reagents":
        tender_text = tender_category.lower()

        # Map keywords to sub_categories
        subcategory_keywords = {
            "hematology": "Hematology",
            "haematology": "Hematology",
            "biochemistry": ["BS120_200", "ER"],  # AirQuant BS and ER reagents
            "electrolyte": "SAA",  # Calibrator/Control
            "coagulation": "TIA",  # Turbidimetry
            "immunoassay": "TIA",
            "nephelometry": "PRV",  # Proviso Nephelometry
            "turbidimetry": "TIA",
        }

        # Check if tender mentions any sub_category keyword
        for keyword, subcategories in subcategory_keywords.items():
            if keyword in tender_text:
                # Handle both single subcategory and list of subcategories
                if isinstance(subcategories, str):
                    subcategories = [subcategories]

                # Return ALL products with matching sub_category
                category_matches = []
                for p in products:
                    if p.get("sub_category") in subcategories:
                        category_matches.append(
                            {
                                "product": p,
                                "category_score": 0.950,
                                "spec_score": 0.500,
                                "combined_score": 0.792,  # (0.95 * 0.65) + (0.50 * 0.35)
                            }
                        )

                if category_matches:
                    print(
                        f"   🎯 Sub-category match: Found {len(category_matches)} products in '{subcategories}'"
                    )
                    # Return all matches, sorted by product_name
                    category_matches.sort(
                        key=lambda x: x["product"].get("product_name", "")
                    )
                    return (
                        category_matches[:top_k]
                        if len(category_matches) > top_k
                        else category_matches
                    )

    # Standard text-based matching for all departments
    matches = []

    for product in products:
        category_score = _score_single_product_category(
            tender_category, product, department
        )

        # HARD FAIL EARLY
        if category_score == 0.0:
            continue

        spec_score = match_technical_specs(technical_specs, product)

        # Weighted score
        combined_score = (category_score * 0.65) + (spec_score * 0.35)

        if combined_score >= min_score:
            matches.append(
                {
                    "product": product,
                    "category_score": round(category_score, 3),
                    "spec_score": round(spec_score, 3),
                    "combined_score": round(combined_score, 3),
                }
            )

    matches.sort(key=lambda x: x["combined_score"], reverse=True)
    return matches[:top_k]


# -------------------------------------------------
# OUTPUT FORMATTER
# -------------------------------------------------


def format_match_results(matches: List[Dict]) -> str:
    if not matches:
        return "❌ No matching products found"

    lines = [f"Found {len(matches)} candidate product(s):\n"]

    for i, m in enumerate(matches, 1):
        p = m["product"]
        lines.append(f"{i}. {p.get('instrument_name', 'Unknown')}")
        lines.append(f"   Type: {p.get('type', 'N/A')}")
        lines.append(f"   Segment: {p.get('segment', 'N/A')}")
        lines.append(
            f"   Scores → Category: {m['category_score']} | "
            f"Specs: {m['spec_score']} | Combined: {m['combined_score']}"
        )
        lines.append("")

    return "\n".join(lines)


# -------------------------------------------------
# TEST
# -------------------------------------------------

if __name__ == "__main__":

    products = load_analyser_products()
    print(f"Loaded {len(products)} products\n")

    tender_category = "5 Part Automated Hematology Analyser"
    technical_specs = {
        "Type of system offered": "Closed system",
        "Analysis principle": "Laser based scatter analysis",
        "Type of cell counting": "5 part WBC differential",
    }

    matches = find_matching_products(
        tender_category, technical_specs, products, top_k=5
    )

    print(format_match_results(matches))

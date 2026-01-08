#!/usr/bin/env python3
"""
ollama_product_matcher.py

Stage-2 LLM-based intelligent product ranking.
Runs ONLY after deterministic filtering.

Responsibilities:
1. Enforce HARD eligibility rules (non-negotiable)
2. Use LLM to rank eligible products by technical intent
3. NEVER hallucinate or override hard rules
"""

import re
import requests
from typing import List, Dict, Optional

# ---------------------------------------------------------
# OLLAMA CONFIG
# ---------------------------------------------------------

OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "llama3.2:latest"  # you can switch to deepseek later


# ---------------------------------------------------------
# HARD RULE UTILITIES (MANDATORY FILTER)
# ---------------------------------------------------------


def extract_required_part_count(text: str) -> Optional[int]:
    match = re.search(r"\b(\d)\s*part\b", text.lower())
    return int(match.group(1)) if match else None


def extract_product_part_count(product: Dict) -> Optional[int]:
    text = (
        f"{product.get('type','')} "
        f"{product.get('instrument_name','')} "
        f"{product.get('segment','')}"
    ).lower()
    # Updated regex to handle both "3-Part" and "3 Part"
    match = re.search(r"\b(\d)[\s-]*part\b", text)
    return int(match.group(1)) if match else None


def is_product_eligible(
    tender_category: str,
    tender_specs: Dict,
    product: Dict,
    department: str = "analyser",
) -> bool:
    # Endo products don't have domain guards or part-count checks
    if department == "endo":
        return True

    # Analyser-specific validation
    tender_text = tender_category.lower()
    product_type = product.get("type", "").lower()

    # Analyzer domain sanity
    if "hematology" in tender_text and "hematology" not in product_type:
        return False

    if "biochemistry" in tender_text and "biochemistry" not in product_type:
        return False

    # Part-count enforcement: MUST match exactly (5-part → 5-part only)
    required_part = extract_required_part_count(tender_category)
    product_part = extract_product_part_count(product)

    if required_part and product_part:
        if product_part != required_part:
            print(
                f"   ❌ Part mismatch: Tender={required_part}-part, Product={product_part}-part → REJECTED: {product.get('instrument_name')}"
            )
            return False
    elif required_part and not product_part:
        print(
            f"   ⚠️  Could not extract part count from: {product.get('instrument_name')}"
        )

    return True


# ---------------------------------------------------------
# CATEGORY PRE-FILTERING (SOFT)
# ---------------------------------------------------------


def extract_category_keywords(category: str) -> List[str]:
    words = re.findall(r"\b\w+\b", category.lower())
    stop_words = {"the", "a", "an", "and", "or", "with", "for", "of", "system", "based"}
    return [w for w in words if w not in stop_words and len(w) > 2]


def filter_products_by_category(
    products: List[Dict], keywords: List[str]
) -> List[Dict]:
    filtered = []
    for p in products:
        text = f"{p.get('type','')} {p.get('segment','')} {p.get('instrument_name','')}".lower()
        if any(k in text for k in keywords):
            filtered.append(p)
    return filtered or products


# ---------------------------------------------------------
# LLM SCORING (RANKING ONLY)
# ---------------------------------------------------------


def build_product_summary(product: Dict) -> str:
    summary = f"""
Product Name: {product.get('instrument_name','Unknown')}
Type: {product.get('type','N/A')}
Segment: {product.get('segment','N/A')}
Automation Level: {product.get('automation_level','N/A')}

Technical Specifications:
"""

    specs = product.get("technical_specifications", {})
    for k, v in specs.items():
        if isinstance(v, (str, int, float, list)):
            summary += f"- {k}: {v}\n"

    return summary


def extract_score(text: str) -> int:
    """
    Robust score extraction from LLM output
    """
    nums = re.findall(r"\b(\d{1,3})\b", text)
    if not nums:
        return 0
    score = int(nums[0])
    return max(0, min(100, score))


def score_product_with_llm(
    tender_category: str, tender_specs: Dict, product: Dict
) -> int:
    tender_block = f"Category: {tender_category}\n\nTechnical Requirements:\n"
    for k, v in tender_specs.items():
        tender_block += f"- {k}: {v}\n"

    product_block = build_product_summary(product)

    prompt = f"""
You are a SENIOR MEDICAL TENDER EVALUATION EXPERT.

Score how well the PRODUCT matches the TENDER on a scale of 0–100.

RULES:
- Focus ONLY on technical capability
- Ignore warranty, pricing, AMC, CMC
- Use intent-based evaluation
- Equivalent or superior technology is acceptable
- Do NOT be conservative

TENDER:
{tender_block}

PRODUCT:
{product_block}

Respond with ONLY ONE NUMBER (0–100).
"""

    try:
        response = requests.post(
            OLLAMA_API_URL,
            json={
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.1, "num_predict": 6},
            },
            timeout=40,
        )

        if response.status_code == 200:
            text = response.json().get("response", "").strip()
            return extract_score(text)

    except Exception as e:
        print("LLM error:", e)

    return 0


# ---------------------------------------------------------
# MAIN ENTRY POINT
# ---------------------------------------------------------


def find_best_product_with_llm(
    tender_category: str,
    tender_specs: Dict,
    products: List[Dict],
    department: str = "analyser",
    top_k: int = 3,
) -> List[Dict]:

    print(f"   🤖 LLM ranking started for {len(products)} products")

    keywords = extract_category_keywords(tender_category)
    prefiltered = filter_products_by_category(products, keywords)

    eligible = [
        p
        for p in prefiltered
        if is_product_eligible(tender_category, tender_specs, p, department)
    ]

    if not eligible:
        print("   ❌ No products passed hard eligibility rules")
        return []

    print(f"   ✅ Eligible products after hard rules: {len(eligible)}")

    matches = []

    for i, product in enumerate(eligible[:10], 1):
        print(
            f"   Scoring product {i}/{min(10,len(eligible))}: {product.get('instrument_name','Unknown')}",
            end="\r",
        )

        score = score_product_with_llm(tender_category, tender_specs, product)

        # ⭐ IMPORTANT: apply floor score
        if score < 40:
            score = 40

        matches.append(
            {
                "product": product,
                "relevancy_score": score,
                "combined_score": round(score / 100, 3),
            }
        )

    print(f"\n   ✅ LLM scored {len(matches)} products")

    matches.sort(key=lambda x: x["relevancy_score"], reverse=True)
    return matches[:top_k]

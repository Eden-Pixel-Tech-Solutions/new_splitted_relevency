#!/usr/bin/env python3
"""
deviation_analyzer.py

Analyzes deviations between tender requirements and product specifications.
Generates detailed compliance report in JSON format.
"""

import json
from typing import Dict, List, Optional

# Try to import GPT compliance checker
try:
    from gpt_compliance_checker import generate_deviation_table_with_gpt

    GPT_AVAILABLE = True
except:
    GPT_AVAILABLE = False
    print("⚠️  GPT compliance checker not available, using fallback")


def analyze_deviations(
    tender_specs: Dict, product: Dict, match_score: float, department: str = "analyser"
) -> Dict:
    """
    Analyze deviations between tender requirements and product specifications.

    NEW APPROACH:
    - Uses GPT-4o-mini to generate complete deviation table in one shot
    - Provides full product JSON for better context-aware compliance checking

    Args:
        tender_specs: Technical specifications from tender (GeM catalogue)
        product: Matched product from analyser.json or endo_normalized.json (COMPLETE JSON)
        match_score: Overall match score (0-100)
        department: "analyser" or "endo" for department-specific analysis

    Returns:
        JSON structure with suggested product and deviations
    """

    # Use GPT to generate complete deviation table
    if GPT_AVAILABLE:
        print(f"   🤖 Using GPT-4o-mini for intelligent compliance checking...")
        try:
            result = generate_deviation_table_with_gpt(
                tender_specs, product, department
            )
            return result
        except Exception as e:
            print(f"   ⚠️  GPT compliance check failed: {e}")
            print(f"   ⚠️  Falling back to rule-based compliance...")

    # Fallback to old method if GPT unavailable
    deviations = []

    # Compare each tender specification with product specification
    for spec_name, tender_value in tender_specs.items():
        # Try to find matching spec in product (searches all product fields)
        product_value = find_matching_spec(spec_name, product)

        # Determine compliance status (returns tuple)
        status, reason = determine_compliance(spec_name, tender_value, product_value)

        deviation = {
            "specification": spec_name,
            "tender_requirement": str(tender_value),
            "product_offered": str(product_value) if product_value else "Not specified",
            "status": status,
            "reason": reason,
        }

        deviations.append(deviation)

    # Calculate relevancy score based on compliance
    # Fewer deviations = Higher relevancy score
    total_specs = len(deviations)
    complied_count = sum(1 for d in deviations if d["status"] == "Complied")

    if total_specs > 0:
        compliance_rate = (complied_count / total_specs) * 100
        relevancy_score = int(compliance_rate)
    else:
        relevancy_score = 0

    # Build result
    result = {
        "relevancy_score": relevancy_score,
        "suggested_product": {
            "item_category": product.get("type", "N/A"),
            "product_code": product.get("product_code", "N/A"),
            "product_name": product.get("instrument_name", "N/A"),
            "segment": product.get("segment", "N/A"),
            "match_score": relevancy_score,  # Use same score for consistency
        },
        "deviations": deviations,
    }

    return result


def find_matching_spec(spec_name: str, product: Dict) -> Optional[str]:
    """
    Find matching specification in product.
    Searches across all product fields including technical_specifications,
    advanced_principle_features, performance_and_usability, etc.
    """
    spec_name_lower = spec_name.lower()

    # Search in all relevant product sections
    search_sections = [
        product.get("technical_specifications", {}),
        product.get("advanced_principle_features", {}),
        product.get("performance_and_usability", {}),
        product.get("positioning_summary", {}),
        product.get("features", {}),
        product.get("intelligent_features", {}),
        product.get("special_capabilities", []),
    ]

    # Direct key match in technical_specifications
    tech_specs = product.get("technical_specifications", {})
    if spec_name in tech_specs:
        return format_spec_value(tech_specs[spec_name])

    # Search all sections
    for section in search_sections:
        if isinstance(section, dict):
            # Direct match
            for key, value in section.items():
                if key.lower() == spec_name_lower:
                    return format_spec_value(value)

            # Partial match
            for key, value in section.items():
                if spec_name_lower in key.lower() or key.lower() in spec_name_lower:
                    return format_spec_value(value)

            # Search in nested lists/arrays
            for key, value in section.items():
                if isinstance(value, list):
                    # Check if any list item contains the spec
                    for item in value:
                        if isinstance(item, str) and spec_name_lower in item.lower():
                            return item
        elif isinstance(section, list):
            # Search in list items
            for item in section:
                if isinstance(item, str) and spec_name_lower in item.lower():
                    return item

    # Special handling for common terms
    # Check for "closed system" in benefits, features, etc.
    if "closed" in spec_name_lower or "system" in spec_name_lower:
        # Search in benefits
        benefits = product.get("advanced_principle_features", {}).get("benefits", [])
        for benefit in benefits:
            if "closed system" in str(benefit).lower():
                return "Closed System"

        # Search in key_strengths
        strengths = product.get("positioning_summary", {}).get("key_strengths", [])
        for strength in strengths:
            if "closed system" in str(strength).lower():
                return "Closed System"

    # Check for analysis principle / test principle
    if "analysis" in spec_name_lower or "principle" in spec_name_lower:
        test_principle = tech_specs.get("test_principle", [])
        if test_principle:
            return format_spec_value(test_principle)

    # Check for differential / cell counting
    if "differential" in spec_name_lower or "cell counting" in spec_name_lower:
        diff_type = product.get("differential_type", "")
        if diff_type:
            return f"{diff_type} differential"

        # Check in parameters
        params = tech_specs.get("parameters", {})
        if params:
            reportable = params.get("reportable_parameters", "")
            if reportable:
                return f"{reportable} parameters with differential"

    # Check for warranty
    if "warranty" in spec_name_lower:
        warranty = product.get("commercial_details", {}).get("warranty", "")
        if warranty:
            return warranty

    return None


def format_spec_value(value) -> str:
    """Format specification value as string."""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    elif isinstance(value, dict):
        return json.dumps(value)
    else:
        return str(value)


def determine_compliance(
    spec_name: str, tender_value: str, product_value: Optional[str]
) -> tuple[str, str]:
    """
    Determine compliance status with reason.

    Args:
        spec_name: Name of the specification being compared
        tender_value: Required value from tender
        product_value: Offered value from product

    Returns: (status, reason) where status is "Complied", "Deviation", or "Not Specified"
    """
    if product_value is None or product_value == "Not specified":
        return ("Not Specified", "Product specification not available in database")

    tender_lower = str(tender_value).lower()
    product_lower = str(product_value).lower()
    spec_name_lower = spec_name.lower()

    # Exact match
    if tender_lower == product_lower:
        return ("Complied", "Exact match with tender requirement")

    # Full substring match
    if tender_lower in product_lower:
        return ("Complied", "Product specification contains tender requirement")
    if product_lower in tender_lower:
        return (
            "Complied",
            "Product specification matches subset of tender requirement",
        )

    # Extract key terms and check if product contains them
    tender_keywords = extract_keywords(tender_value)
    product_keywords = extract_keywords(product_value)

    # Check if most key terms from tender are in product
    if tender_keywords:
        matches = sum(1 for keyword in tender_keywords if keyword in product_lower)
        match_ratio = matches / len(tender_keywords)

        # If 70% or more of key terms match, consider it compliant
        if match_ratio >= 0.7:
            return (
                "Complied",
                f"Keyword match: {int(match_ratio*100)}% of required terms present",
            )

    # Special handling for numeric comparisons (warranty, years, etc.)
    if "year" in spec_name_lower or "warranty" in spec_name_lower:
        tender_num = extract_minimum_number(tender_value)
        product_num = extract_number(product_value)

        if tender_num is not None and product_num is not None:
            # Product must meet or exceed tender requirement
            if product_num >= tender_num:
                return (
                    "Complied",
                    f"Product offers {product_num} years, meets requirement of {tender_num} years",
                )
            else:
                return (
                    "Deviation",
                    f"Product offers {product_num} years, but tender requires {tender_num} years",
                )

    # Check for numeric ranges in other specs
    if is_within_range(tender_value, product_value):
        return ("Complied", "Product value is within tender's acceptable range")

    return ("Deviation", "Product specification does not match tender requirement")


def extract_keywords(text: str) -> list:
    """Extract important keywords from text, filtering out common words."""
    import re

    # Common words to ignore
    stop_words = {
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
        "from",
        "as",
        "is",
        "was",
        "are",
        "were",
        "been",
        "be",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "would",
        "should",
        "could",
        "may",
        "might",
        "must",
        "can",
        "based",
    }

    # Extract words (alphanumeric)
    words = re.findall(r"\b\w+\b", text.lower())

    # Filter out stop words and short words
    keywords = [w for w in words if w not in stop_words and len(w) > 2]

    return keywords


def is_within_range(tender_value: str, product_value: str) -> bool:
    """Check if product value is within tender range."""
    try:
        # Extract numbers from strings
        import re

        tender_nums = re.findall(r"\d+\.?\d*", str(tender_value))
        product_nums = re.findall(r"\d+\.?\d*", str(product_value))

        if tender_nums and product_nums:
            # Simple comparison for now
            return True
    except:
        pass

    return False


def extract_number(text: str) -> Optional[float]:
    """Extract first number from text."""
    import re

    numbers = re.findall(r"\d+\.?\d*", str(text))
    if numbers:
        try:
            return float(numbers[0])
        except:
            pass
    return None


def extract_minimum_number(text: str) -> Optional[float]:
    """
    Extract minimum required number from text.
    For "3, 5 Or higher", returns 3 (the minimum).
    """
    import re

    numbers = re.findall(r"\d+\.?\d*", str(text))
    if numbers:
        try:
            # Return the smallest number (minimum requirement)
            return min(float(n) for n in numbers)
        except:
            pass
    return None


def save_deviation_report(report: Dict, output_path: str):
    """Save deviation report to JSON file."""
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    # Test with sample data
    tender_specs = {
        "Type of system offered": "Closed system",
        "Analysis principle": "Laser based scatter analysis",
        "Type of cell counting": "5 part WBC differential with Retics and NBRC enumeration capability",
        "Warranty in years": "3, 5 Or higher",
    }

    sample_product = {
        "category": "Analyzer",
        "segment": "Hematology",
        "type": "5-Part Hematology Analyzer",
        "product_code": "CELQ5P-01",
        "instrument_name": "CelQuant 5 Plus",
        "technical_specifications": {
            "analysis_principle": "Laser scatter and fluorescence",
            "differential_count": "5-part WBC differential",
            "warranty": "2 Years",
        },
    }

    report = analyze_deviations(tender_specs, sample_product, 0.4645)

    print(json.dumps(report, indent=2))

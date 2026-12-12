import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from docx import Document
from app.db.database import SessionLocal
from app.models.ingredient import Ingredient
import re

def normalize_name(name: str) -> str:
    """Lowercase, strip, and collapse multiple spaces."""
    if not name:
        return ""
    name = name.lower()
    name = re.sub(r'\s+', ' ', name)
    return name.strip()

def extract_canonical_items(docx_path: str):
    """Extract canonical stock items from the docx file.
    Returns a list of tuples: (stock_code, stock_name, category, unit, stock_type)
    """
    doc = Document(docx_path)
    canonical_items = []
    for table in doc.tables:
        # Check if this table is the canonical list by looking at the first row
        if len(table.rows) == 0:
            continue
        first_row = [cell.text.strip() for cell in table.rows[0].cells]
        # We expect the first row to have at least: Stock ID, Stock Name, Category, Stock Type, Suggested Unit
        if len(first_row) >= 5 and "Stock ID" in first_row[0] and "Stock Name" in first_row[1] and "Category" in first_row[2] and "Stock Type" in first_row[3] and "Suggested Unit" in first_row[4]:
            # Process the rows starting from the second row (skip header)
            for row in table.rows[1:]:
                cells = [cell.text.strip() for cell in row.cells]
                if len(cells) < 5:
                    continue
                stock_code, stock_name, category, stock_type, unit = cells[:5]
                # Skip empty rows
                if not stock_code and not stock_name:
                    continue
                canonical_items.append((stock_code, stock_name, category, stock_type, unit))
            break  # We assume there is only one such table
    return canonical_items

def seed_stock_master():
    db = SessionLocal()
    try:
        docx_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'Annapoorani_Canonical_Stock_Master_and_Admin_Spec.docx')
        if not os.path.exists(docx_path):
            print(f"Docx file not found at {docx_path}")
            return
        canonical_items = extract_canonical_items(docx_path)
        print(f"Extracted {len(canonical_items)} canonical items from docx.")

        # Build maps from canonical list
        code_to_canonical = {}
        name_to_canonicals = {}
        for code, name, category, stock_type, unit in canonical_items:
            code_to_canonical[code] = (name, category, stock_type, unit)
            norm_name = normalize_name(name)
            if norm_name not in name_to_canonicals:
                name_to_canonicals[norm_name] = []
            name_to_canonicals[norm_name].append(code)

        used_codes = set()

        # Step 1: Match existing ingredients by normalized name (if unambiguous)
        existing_ingredients = db.query(Ingredient).all()
        for ing in existing_ingredients:
            norm_name = normalize_name(ing.name)
            if norm_name in name_to_canonicals and len(name_to_canonicals[norm_name]) == 1:
                canonical_code = name_to_canonicals[norm_name][0]
                if ing.code != canonical_code:
                    # Update the code to match canonical
                    ing.code = canonical_code
                    # Update other fields
                    name, category, stock_type, unit = code_to_canonical[canonical_code]
                    ing.name = name
                    ing.category = category
                    ing.unit = unit
                    # Note: we do not reset current_stock, reorder_threshold, is_active
                    used_codes.add(canonical_code)
                    print(f"Updated existing ingredient {ing.id} from code {ing.code} to {canonical_code} and set name={name}, category={category}, unit={unit}")
                else:
                    used_codes.add(canonical_code)
            # else: leave as is for now

        # Step 2: Process canonical list
        for code, name, category, stock_type, unit in canonical_items:
            if code in used_codes:
                continue
            existing = db.query(Ingredient).filter(Ingredient.code == code).first()
            if existing:
                # Update fields
                existing.name = name
                existing.category = category
                existing.unit = unit
                # Note: we do not touch current_stock, reorder_threshold, is_active
                used_codes.add(code)
                print(f"Updated existing ingredient with code {code} to name={name}, category={category}, unit={unit}")
            else:
                # Insert new
                ing = Ingredient(
                    code=code,
                    name=name,
                    category=category,
                    unit=unit,
                    current_stock=0.0,
                    reorder_threshold=0.0,
                    is_active=True
                )
                db.add(ing)
                used_codes.add(code)
                print(f"Inserted new ingredient with code={code}, name={name}, category={category}, unit={unit}")

        db.commit()
        print("Seeding complete.")
    except Exception as e:
        db.rollback()
        print(f"Error: {e}")
        raise
    finally:
        db.close()

if __name__ == "__main__":
    seed_stock_master()

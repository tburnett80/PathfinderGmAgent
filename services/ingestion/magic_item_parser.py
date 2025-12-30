#!/usr/bin/env python3
"""
Magic Items Parser for d20pfsrd.com

Parses magic item pages from HTML snapshots and converts them to structured JSON.

Magic items include: rings, wands, rods, staffs, potions, scrolls, wondrous items, 
magic weapons, magic armor, artifacts, cursed items, etc.

Usage:
    python magic_item_parser.py <input_file>.html [--output output.json]
    python magic_item_parser.py <input_dir> --batch [--output output_dir]
"""

import argparse
import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag


@dataclass
class MagicItemData:
    """
    Structured representation of a Pathfinder 1E magic item.
    
    Fields are designed to capture all common item properties across categories.
    """
    # Core identification
    name: str = ""
    item_category: str = ""  # ring, wand, rod, staff, potion, scroll, wondrous, weapon, armor, artifact, cursed
    
    # Stats line (from first paragraph)
    aura: str = ""  # "faint abjuration", "moderate transmutation", etc.
    caster_level: str = ""  # "CL 5th", "CL 11th", etc.
    slot: str = ""  # "ring", "none", "head", "body", "hands", etc.
    price: str = ""  # "2,000 gp", "varies", etc.
    weight: str = ""  # "—", "2 lbs.", etc.
    
    # Description section
    description: str = ""  # Full item description/powers
    
    # Construction section
    construction_cost: str = ""
    construction_feats: list[str] = field(default_factory=list)
    construction_spells: list[str] = field(default_factory=list)
    construction_special: str = ""  # Special requirements
    
    # Additional properties (for specific item types)
    charges: str = ""  # For wands/staves: "50 charges"
    spell_level: str = ""  # For potions/scrolls/wands
    spell_name: str = ""  # For potions/scrolls/wands
    
    # Metadata
    source_url: str = ""
    source_book: str = ""  # Extracted from copyright section


def parse_file(html_path: Path, verbose: bool = False) -> Optional[MagicItemData]:
    """
    Parse a single magic item HTML file.
    
    Args:
        html_path: Path to HTML file
        verbose: Print debug info
    
    Returns:
        MagicItemData instance or None if parsing failed
    """
    if verbose:
        print(f"Parsing: {html_path}", flush=True)
    
    try:
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
    except Exception as e:
        print(f"Error reading {html_path}: {e}")
        return None
    
    soup = BeautifulSoup(html, "lxml")
    
    # Extract source URL first (needed for category detection)
    source_url = _extract_base_url(soup)
    
    # Find main article tag
    article = soup.find("article")
    if not article:
        if verbose:
            print("  No <article> tag found", flush=True)
        return None
    
    # Extract item category from article class or URL
    # e.g., class="magicitems rings ringofprotection ..."
    item_category = "unknown"
    article_classes = article.get("class", [])
    for cls in article_classes:
        if cls in ["rings", "wands", "rods", "staves", "potions", "scrolls", 
                   "wondrous-items", "wondrousitems", "magic-weapons", "magic-armor", 
                   "artifacts", "cursed-items"]:
            item_category = cls
            break
    
    # If still unknown, try to infer from URL path
    if item_category == "unknown" and source_url:
        url_lower = source_url.lower()
        if "/rings/" in url_lower:
            item_category = "rings"
        elif "/wands/" in url_lower:
            item_category = "wands"
        elif "/rods/" in url_lower:
            item_category = "rods"
        elif "/staves/" in url_lower or "/staffs/" in url_lower:
            item_category = "staves"
        elif "/potions/" in url_lower:
            item_category = "potions"
        elif "/scrolls/" in url_lower:
            item_category = "scrolls"
        elif "/wondrous-items/" in url_lower:
            item_category = "wondrous-items"
        elif "/magic-weapons/" in url_lower:
            item_category = "magic-weapons"
        elif "/magic-armor/" in url_lower:
            item_category = "magic-armor"
        elif "/artifacts/" in url_lower:
            item_category = "artifacts"
        elif "/cursed-items/" in url_lower:
            item_category = "cursed-items"
    
    # Parse the article content
    item = _parse_item_from_article(article, source_url, item_category, verbose)
    
    if not item:
        return None
    
    # Validate: must have at least name and some content
    if not item.name:
        if verbose:
            print("  Validation failed: no name", flush=True)
        return None
    
    # Skip empty/category pages (no actual item data)
    if not item.description and not item.aura and not item.price:
        if verbose:
            print(f"  Skipping empty/category page: {item.name}", flush=True)
        return None
    
    if verbose:
        print(f"  ✓ Parsed: {item.name}", flush=True)
        print(f"    Category: {item.item_category}", flush=True)
        print(f"    Aura: {item.aura}", flush=True)
        print(f"    CL: {item.caster_level}", flush=True)
        print(f"    Price: {item.price}", flush=True)
    
    return item


def _extract_base_url(soup: BeautifulSoup) -> str:
    """Extract source URL from <base> tag."""
    base_tag = soup.find("base")
    if base_tag and base_tag.get("href"):
        return base_tag["href"]
    return ""


def _parse_item_from_article(
    article: Tag, 
    source_url: str, 
    item_category: str,
    verbose: bool
) -> Optional[MagicItemData]:
    """
    Parse magic item data from article tag.
    
    Structure:
    - <h1> contains item name
    - First <p> contains stats line (Aura, CL, Slot, Price, Weight)
    - <p class="divider">DESCRIPTION</p>
    - Description paragraphs
    - <p class="divider">CONSTRUCTION REQUIREMENTS</p>
    - Construction paragraph
    - Copyright section
    """
    item = MagicItemData(source_url=source_url, item_category=item_category)
    
    # Find article content div
    content_div = article.find("div", {"id": "article-content"})
    if not content_div:
        content_div = article
    
    # Extract name from <h1>
    h1 = content_div.find("h1")
    if h1:
        item.name = h1.get_text(strip=True)
    
    # Find all paragraphs
    paragraphs = content_div.find_all("p", recursive=True)
    
    # State machine for parsing sections
    current_section = "header"
    header_parsed = False
    description_parts = []
    
    for p in paragraphs:
        # Skip breadcrumbs and other non-content paragraphs
        if "breadcrumbs" in p.get("class", []):
            continue
        
        # Check for section dividers
        if "divider" in p.get("class", []):
            text = p.get_text(strip=True)
            if "DESCRIPTION" in text:
                current_section = "description"
                continue
            elif "CONSTRUCTION" in text:
                current_section = "construction"
                continue
        
        # Parse based on current section
        if current_section == "header" and not header_parsed:
            _parse_stats_line(p, item, verbose)
            header_parsed = True
        
        elif current_section == "description":
            # Collect description paragraphs
            text = p.get_text(separator=" ", strip=True)
            if text and "Section 15" not in text:
                description_parts.append(text)
        
        elif current_section == "construction":
            _parse_construction_line(p, item, verbose)
            # After construction, we're done with main content
            break
    
    # Join description
    item.description = "\n\n".join(description_parts)
    
    # Extract source book from copyright section
    copyright_div = content_div.find("div", {"class": "section15"})
    if copyright_div:
        item.source_book = _extract_source_book(copyright_div)
    
    return item


def _parse_stats_line(p: Tag, item: MagicItemData, verbose: bool) -> None:
    """
    Parse the stats line (first paragraph with Aura, CL, Slot, Price, Weight).
    
    Example:
    <p><b>Aura</b> faint abjuration; <b>CL</b> 5th; <b>Slot</b> ring; <b>Price</b> 2,000 gp (+1); <b>Weight</b> —</p>
    """
    # Get text preserving structure
    text = p.get_text(separator=" ", strip=True)
    
    # Split by semicolon to get individual stats
    parts = [part.strip() for part in text.split(";")]
    
    for part in parts:
        part_lower = part.lower()
        
        # Aura: "Aura faint abjuration"
        if part_lower.startswith("aura "):
            item.aura = part[5:].strip()  # Remove "Aura "
        
        # CL: "CL 5th"
        elif part_lower.startswith("cl "):
            item.caster_level = part[3:].strip()
        
        # Slot: "Slot ring"
        elif part_lower.startswith("slot "):
            item.slot = part[5:].strip()
        
        # Price: "Price 2,000 gp" or "Price 2,000 gp (+1), 8,000 gp (+2)"
        elif part_lower.startswith("price "):
            item.price = part[6:].strip()
        
        # Weight: "Weight —" or "Weight 2 lbs."
        elif part_lower.startswith("weight "):
            item.weight = part[7:].strip()


def _parse_construction_line(p: Tag, item: MagicItemData, verbose: bool) -> None:
    """
    Parse construction requirements paragraph.
    
    Example:
    <p><b>Cost</b> 1,000 gp; <b>Feats</b> Forge Ring; <b>Spells</b> shield of faith; 
       <b>Special</b> creator must be of a level at least three times the bonus</p>
    """
    text = p.get_text(separator=" ", strip=True)
    
    # Split by semicolon
    parts = [part.strip() for part in text.split(";")]
    
    for part in parts:
        part_lower = part.lower()
        
        # Cost: "Cost 1,000 gp"
        if part_lower.startswith("cost "):
            item.construction_cost = part[5:].strip()
        
        # Feats: "Feats Forge Ring, Craft Wondrous Item"
        elif part_lower.startswith("feats "):
            feats_str = part[6:].strip()
            # Split by comma and clean
            item.construction_feats = [
                f.strip() for f in feats_str.split(",") if f.strip()
            ]
        
        # Spells: "Spells shield of faith, magic aura"
        elif part_lower.startswith("spells "):
            spells_str = part[7:].strip()
            # Split by comma and clean
            item.construction_spells = [
                s.strip() for s in spells_str.split(",") if s.strip()
            ]
        
        # Special: "Special creator must be caster level 12th"
        elif part_lower.startswith("special "):
            item.construction_special = part[8:].strip()


def _extract_source_book(copyright_div: Tag) -> str:
    """Extract source book name from copyright section."""
    # Find first link or paragraph with book name
    text = copyright_div.get_text(separator=" ", strip=True)
    
    # Common patterns:
    # "Pathfinder RPG Core Rulebook. Copyright..."
    # "Pathfinder Roleplaying Game Planar Adventures © 2018..."
    
    # Extract first sentence up to "Copyright" or "©"
    match = re.search(r"^(.*?)(?:Copyright|©|\.|$)", text)
    if match:
        book = match.group(1).strip()
        # Remove "Section 15: Copyright Notice" if present
        book = re.sub(r"Section 15:.*?Notice\s*", "", book)
        return book
    
    return ""


def batch_process_items(
    input_dir: Path, 
    output_dir: Path, 
    verbose: bool = False
) -> tuple[int, int]:
    """
    Process all magic item HTML files in a directory (recursive).
    
    Args:
        input_dir: Root directory containing item subdirectories
        output_dir: Directory to write JSON files
        verbose: Print progress
    
    Returns:
        Tuple of (success_count, failure_count)
    """
    if not input_dir.is_dir():
        print(f"Error: {input_dir} is not a directory")
        return (0, 0)
    
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Find all index.html files recursively
    print(f"Scanning {input_dir} for HTML files...", flush=True)
    html_files = list(input_dir.rglob("index.html"))
    
    print(f"Found {len(html_files)} HTML files", flush=True)
    
    success = 0
    failure = 0
    
    for i, html_file in enumerate(html_files, 1):
        # Skip the top-level index.html
        if html_file.parent == input_dir:
            continue
        
        # Show progress every 10 items (or in verbose mode, every item)
        if verbose or (i % 10 == 0):
            print(f"Processing {i}/{len(html_files)}: {html_file.parent.name}", flush=True)
        
        item = parse_file(html_file, verbose=verbose)
        
        if item and item.name:
            # Create output filename from item name
            output_name = re.sub(r"[^\w\s-]", "", item.name.lower())
            output_name = re.sub(r"[-\s]+", "-", output_name)
            output_file = output_dir / f"{output_name}.json"
            
            # Write JSON
            try:
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(asdict(item), f, indent=2, ensure_ascii=False)
                success += 1
            except Exception as e:
                print(f"Error writing {output_file}: {e}")
                failure += 1
        else:
            failure += 1
    
    print(f"\nProcessed {success + failure} items: {success} success, {failure} failures", flush=True)
    
    return (success, failure)


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Parse d20pfsrd.com magic item HTML into structured JSON"
    )
    parser.add_argument(
        "input",
        help="Input HTML file or directory"
    )
    parser.add_argument(
        "--output-dir",
        help="Output JSON file or directory (default: stdout for single file, ./output for batch)"
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Process all HTML files in input directory recursively"
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Print detailed parsing information"
    )
    
    args = parser.parse_args()
    
    input_path = Path(args.input)
    
    if args.batch:
        # Batch mode: process directory
        if not input_path.is_dir():
            print(f"Error: --batch requires a directory, got: {input_path}")
            return 1
        
        output_path = Path(args.output_dir) if args.output_dir else Path("./output/magic_items")
        success, failure = batch_process_items(input_path, output_path, args.verbose)
        
        print(f"\nResults: {success} items parsed successfully, {failure} failures")
        return 0 if failure == 0 else 1
    
    else:
        # Single file mode
        if not input_path.is_file():
            print(f"Error: {input_path} is not a file")
            return 1
        
        item = parse_file(input_path, args.verbose)
        
        if not item:
            print("Failed to parse item")
            return 1
        
        item_json = json.dumps(asdict(item), indent=2, ensure_ascii=False)
        
        if args.output_dir:
            output_path = Path(args.output_dir)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(item_json)
            print(f"Wrote {output_path}")
        else:
            print(item_json)
        
        return 0


if __name__ == "__main__":
    exit(main())

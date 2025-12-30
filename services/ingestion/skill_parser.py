#!/usr/bin/env python3
"""
Skill Parser for d20pfsrd.com

Parses skill pages from HTML snapshots and converts them to structured JSON.

Usage:
    python skill_parser.py <input_file>.html
    python skill_parser.py <input_dir> --batch [--output-dir output_dir]
"""

import argparse
import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup, Tag


@dataclass
class SkillData:
    """
    Structured representation of a Pathfinder 1E skill.
    """
    # Core identification
    name: str = ""
    ability: str = ""  # "Dex", "Int", "Wis", "Cha", etc.
    trained_only: bool = False
    armor_check_penalty: bool = False
    
    # Description
    description: str = ""  # Short summary paragraph
    
    # Common uses and mechanics
    common_uses: list[dict] = field(default_factory=list)  # [{name, description}, ...]
    action: str = ""  # Action type required
    try_again: str = ""  # Can you retry?
    special: str = ""  # Special rules
    modifiers: list[dict] = field(default_factory=list)  # [{name, description}, ...]
    
    # Data tables (DC examples, modifiers, etc.)
    tables: list[dict] = field(default_factory=list)  # [{caption, headers, rows, footnotes}, ...]
    
    # Unchained skill unlocks
    unchained_unlocks: dict = field(default_factory=dict)  # {5: "text", 10: "text", ...}
    
    # Metadata
    source_url: str = ""


def parse_file(html_path: Path, verbose: bool = False) -> Optional[SkillData]:
    """
    Parse a single skill HTML file.
    
    Args:
        html_path: Path to HTML file
        verbose: Print debug info
    
    Returns:
        SkillData instance or None if parsing failed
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
    
    # Extract source URL
    source_url = _extract_base_url(soup)
    
    # Find main article tag
    article = soup.find("article")
    if not article:
        if verbose:
            print("  No <article> tag found", flush=True)
        return None
    
    # Parse the article content
    skill = _parse_skill_from_article(article, source_url, verbose)
    
    if not skill:
        return None
    
    # Validate: must have at least name
    if not skill.name:
        if verbose:
            print("  Validation failed: no name", flush=True)
        return None
    
    if verbose:
        print(f"  ✓ Parsed: {skill.name}", flush=True)
        print(f"    Ability: {skill.ability}", flush=True)
        print(f"    Trained only: {skill.trained_only}", flush=True)
        print(f"    Armor check penalty: {skill.armor_check_penalty}", flush=True)
    
    return skill


def _extract_base_url(soup: BeautifulSoup) -> str:
    """Extract source URL from <base> tag."""
    base_tag = soup.find("base")
    if base_tag and base_tag.get("href"):
        return base_tag["href"]
    return ""


def _parse_skill_from_article(
    article: Tag,
    source_url: str,
    verbose: bool
) -> Optional[SkillData]:
    """
    Parse skill data from article tag.
    
    Structure:
    - <h1> contains skill name with ability and modifiers
      e.g., "Stealth (Dex; Armor Check Penalty)"
    - First <p> is short description
    - <h3> sections: Common Uses, Action, Try Again, Special, Modifiers, etc.
    - Unchained section with skill unlocks
    """
    skill = SkillData(source_url=source_url)
    
    # Find article content div
    content_div = article.find("div", {"id": "article-content"})
    if not content_div:
        content_div = article
    
    # Extract name and modifiers from <h1>
    h1 = content_div.find("h1")
    if h1:
        _parse_skill_name(h1.get_text(strip=True), skill)
    
    # Find first paragraph (description)
    first_p = content_div.find("p", recursive=False)
    if not first_p:
        # Try finding first p after h1
        paragraphs = content_div.find_all("p")
        if paragraphs:
            first_p = paragraphs[0]
    
    if first_p and "toc_title" not in first_p.get("class", []):
        skill.description = first_p.get_text(separator=" ", strip=True)
    
    # Parse sections
    current_section = None
    current_subsection = None
    
    for element in content_div.find_all(["h3", "h4", "p", "ul", "div", "table"]):  # Include tables
        tag_name = element.name
        
        if tag_name == "h3":
            section_text = element.get_text(strip=True)
            current_section = _normalize_section_name(section_text)
            current_subsection = None
        
        elif tag_name == "h4":
            subsection_text = element.get_text(strip=True)
            if current_section == "common_uses":
                current_subsection = subsection_text
            elif "unchained" in subsection_text.lower():
                current_section = "unchained"
        
        elif tag_name == "p":
            text = element.get_text(separator=" ", strip=True)
            if not text:
                continue
            
            # Skip TOC and other non-content
            if "toc_title" in element.get("class", []) or "breadcrumbs" in element.get("class", []):
                continue
            
            if current_section == "common_uses" and current_subsection:
                # Add to common uses
                skill.common_uses.append({
                    "name": current_subsection,
                    "description": text
                })
                current_subsection = None  # Only take first paragraph per subsection
            
            elif current_section == "action":
                skill.action = text
                current_section = None
            
            elif current_section == "try_again":
                skill.try_again = text
                current_section = None
            
            elif current_section == "special":
                if skill.special:
                    skill.special += "\n\n" + text
                else:
                    skill.special = text
        
        elif tag_name == "ul" and current_section == "modifiers":
            # Parse modifier list
            for li in element.find_all("li", recursive=False):
                li_text = li.get_text(separator=" ", strip=True)
                # Extract modifier name (usually bold)
                match = re.match(r"^([^:]+):\s*(.+)$", li_text)
                if match:
                    skill.modifiers.append({
                        "name": match.group(1).strip(),
                        "description": match.group(2).strip()
                    })
                else:
                    skill.modifiers.append({
                        "name": "General",
                        "description": li_text
                    })
        
        elif tag_name == "div":
            # Check if this is unchained unlocks div
            div_style = element.get("style", "")
            if "margin-left" in div_style or "margin-left:" in div_style:
                _parse_unchained_unlocks(element, skill)
            # Also check for content-sidebar or other divs we want to skip
            elif "content-sidebar" in element.get("class", []):
                pass  # Skip sidebar content
        
        elif tag_name == "table":
            # Parse data tables (DC examples, modifiers, etc.)
            table_data = _parse_table(element)
            if table_data:
                # Look for footnotes in immediately following <p class="source"> tags
                next_sibling = element.find_next_sibling()
                while next_sibling and next_sibling.name == "p":
                    if "source" in next_sibling.get("class", []):
                        footnote_text = next_sibling.get_text(separator=" ", strip=True)
                        table_data["footnotes"].append(footnote_text)
                        next_sibling = next_sibling.find_next_sibling()
                    else:
                        break
                
                skill.tables.append(table_data)
    
    # Additional search for unchained unlocks if not found
    if not skill.unchained_unlocks:
        unchained_divs = content_div.find_all("div", style=re.compile(r"margin-left"))
        for div in unchained_divs:
            _parse_unchained_unlocks(div, skill)
            if skill.unchained_unlocks:
                break
    
    return skill


def _parse_skill_name(name_text: str, skill: SkillData) -> None:
    """
    Parse skill name and extract ability and modifiers.
    
    Examples:
    - "Stealth (Dex; Armor Check Penalty)"
    - "Knowledge (Arcana) (Int; Trained Only)"
    - "Perception (Wis)"
    """
    # Split on first parenthesis
    match = re.match(r"^([^(]+)(?:\(([^)]+)\))?", name_text)
    if not match:
        skill.name = name_text
        return
    
    skill.name = match.group(1).strip()
    
    if match.group(2):
        modifiers = match.group(2)
        
        # Extract ability (Str, Dex, Con, Int, Wis, Cha)
        ability_match = re.search(r"\b(Str|Dex|Con|Int|Wis|Cha)\b", modifiers)
        if ability_match:
            skill.ability = ability_match.group(1)
        
        # Check for Trained Only
        if "trained only" in modifiers.lower():
            skill.trained_only = True
        
        # Check for Armor Check Penalty
        if "armor check penalty" in modifiers.lower():
            skill.armor_check_penalty = True


def _normalize_section_name(text: str) -> str:
    """Normalize section heading to identifier."""
    text = text.lower()
    if "common uses" in text:
        return "common_uses"
    elif "action" in text:
        return "action"
    elif "try again" in text or "retry" in text:
        return "try_again"
    elif "special" in text:
        return "special"
    elif "modifier" in text:
        return "modifiers"
    elif "unchained" in text:
        return "unchained"
    return "unknown"


def _parse_table(table: Tag) -> Optional[dict]:
    """
    Parse a data table from skill page.
    Returns dict with caption, headers, rows, and optional footnotes.
    """
    table_data = {
        "caption": "",
        "headers": [],
        "rows": [],
        "footnotes": []
    }
    
    # Get caption
    caption = table.find("caption")
    if caption:
        table_data["caption"] = caption.get_text(strip=True)
    
    # Get headers from thead
    thead = table.find("thead")
    if thead:
        header_row = thead.find("tr")
        if header_row:
            for th in header_row.find_all(["th", "td"]):
                table_data["headers"].append(th.get_text(separator=" ", strip=True))
    
    # Get data rows from tbody
    tbody = table.find("tbody")
    if tbody:
        for tr in tbody.find_all("tr"):
            row = []
            for td in tr.find_all(["td", "th"]):
                # Get text, preserving sup/sub tags as text
                cell_text = td.get_text(separator=" ", strip=True)
                row.append(cell_text)
            if row:
                table_data["rows"].append(row)
    
    # Look for footnotes in following <p> tags with class="source"
    # Note: This needs to be done by the caller since we don't have access to siblings here
    
    # Only return if we have meaningful data
    if table_data["headers"] or table_data["rows"]:
        return table_data
    
    return None



def _parse_unchained_unlocks(div: Tag, skill: SkillData) -> None:
    """Parse unchained skill unlock bonuses."""
    # Look for paragraphs with rank patterns
    for p in div.find_all("p"):
        text = p.get_text(separator=" ", strip=True)
        
        # Pattern allows optional spaces before the colon: "5 Ranks : description" or "5 Ranks: description"
        match = re.match(r"^(\d+)\s+Ranks?\s*:\s*(.+)$", text, re.IGNORECASE)
        if not match:
            # Try searching anywhere in text (not just start)
            match = re.search(r"(\d+)\s+Ranks?\s*:\s*(.+)", text, re.IGNORECASE)
        
        if match:
            rank = int(match.group(1))
            description = match.group(2).strip()
            skill.unchained_unlocks[rank] = description


def batch_process_skills(
    input_dir: Path,
    output_dir: Path,
    verbose: bool = False
) -> tuple[int, int]:
    """
    Process all skill HTML files in a directory.
    
    Args:
        input_dir: Root directory containing skill subdirectories
        output_dir: Directory to write JSON files
        verbose: Print progress
    
    Returns:
        Tuple of (success_count, failure_count)
    """
    if not input_dir.is_dir():
        print(f"Error: {input_dir} is not a directory")
        return (0, 0)
    
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Find all index.html files
    print(f"Scanning {input_dir} for HTML files...", flush=True)
    html_files = list(input_dir.rglob("index.html"))
    
    print(f"Found {len(html_files)} HTML files", flush=True)
    
    success = 0
    failure = 0
    
    for i, html_file in enumerate(html_files, 1):
        # Skip the top-level index.html
        if html_file.parent == input_dir:
            continue
        
        # Show progress every 5 items (or in verbose mode, every item)
        if verbose or (i % 5 == 0):
            print(f"Processing {i}/{len(html_files)}: {html_file.parent.name}", flush=True)
        
        skill = parse_file(html_file, verbose=verbose)
        
        if skill and skill.name:
            # Create output filename from skill name
            output_name = re.sub(r"[^\w\s-]", "", skill.name.lower())
            output_name = re.sub(r"[-\s]+", "-", output_name)
            output_file = output_dir / f"{output_name}.json"
            
            # Write JSON
            try:
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(asdict(skill), f, indent=2, ensure_ascii=False)
                success += 1
            except Exception as e:
                print(f"Error writing {output_file}: {e}")
                failure += 1
        else:
            failure += 1
    
    print(f"\nProcessed {success + failure} skills: {success} success, {failure} failures", flush=True)
    
    return (success, failure)


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Parse d20pfsrd.com skill HTML into structured JSON"
    )
    parser.add_argument(
        "input",
        help="Input HTML file or directory"
    )
    parser.add_argument(
        "--output-dir",
        help="Output JSON file or directory (default: stdout for single file, ./uniform-json/skills for batch)"
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Process all HTML files in input directory"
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
        
        output_path = Path(args.output_dir) if args.output_dir else Path("./uniform-json/skills")
        success, failure = batch_process_skills(input_path, output_path, args.verbose)
        
        print(f"\nResults: {success} skills parsed successfully, {failure} failures")
        return 0 if failure == 0 else 1
    
    else:
        # Single file mode
        if not input_path.is_file():
            print(f"Error: {input_path} is not a file")
            return 1
        
        skill = parse_file(input_path, args.verbose)
        
        if not skill:
            print("Failed to parse skill")
            return 1
        
        skill_json = json.dumps(asdict(skill), indent=2, ensure_ascii=False)
        
        if args.output_dir:
            output_path = Path(args.output_dir)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(skill_json)
            print(f"Wrote {output_path}")
        else:
            print(skill_json)
        
        return 0


if __name__ == "__main__":
    exit(main())

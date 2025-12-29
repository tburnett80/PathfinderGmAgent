#!/usr/bin/env python3
"""
Class Parser for d20pfsrd.com HTML Snapshots

Extracts structured class data from crawled HTML pages and outputs canonical JSON.
"""

from __future__ import annotations
import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional
from bs4 import BeautifulSoup, Tag, NavigableString


@dataclass
class ClassData:
    """Structured class data"""
    name: str
    description: str
    class_type: str = "class"  # "class", "archetype", or "prestige_class"
    role: str = ""
    alignment: str = ""
    hit_die: str = ""
    starting_wealth: str = ""
    class_skills: list[str] = field(default_factory=list)
    skill_ranks_per_level: str = ""
    progression_table: dict = field(default_factory=dict)  # {columns: [], rows: []}
    spells_known_table: dict = field(default_factory=dict)  # {columns: [], rows: []} - for spellcasters
    class_features: dict = field(default_factory=dict)  # {feature_name: description}
    favored_class_bonuses: dict = field(default_factory=dict)
    source_url: str = ""


class ClassParser:
    """Parser for d20pfsrd.com class pages"""
    
    def __init__(self):
        # Common field names found in class headers
        self.field_mapping = {
            "role": "role",
            "alignment": "alignment",
            "hit die": "hit_die",
            "hit dice": "hit_die",
            "starting wealth": "starting_wealth",
            "starting gold": "starting_wealth",
        }
    
    def parse_file(self, html_path: Path) -> Optional[ClassData]:
        """
        Parse a class HTML file into structured data.
        
        Args:
            html_path: Path to HTML file
        
        Returns:
            ClassData or None if parsing fails
        """
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        
        soup = BeautifulSoup(html, "lxml")
        
        # Extract source URL from canonical link
        source_url = self._extract_canonical_url(soup)
        if not source_url:
            # Fallback: reconstruct from file path
            source_url = self._path_to_url(html_path)
        
        # Locate article content
        article = soup.find("div", {"id": "article-content", "class": "article-content"})
        if not article:
            raise ValueError(f"No article-content div found in {html_path}")
        
        # Parse class from article
        class_data = self._parse_class_from_article(article, source_url)
        
        return class_data
    
    def _extract_canonical_url(self, soup: BeautifulSoup) -> str:
        """Extract canonical URL from link tag"""
        canonical = soup.find("link", {"rel": "canonical"})
        if canonical and canonical.get("href"):
            return canonical["href"]
        return ""
    
    def _path_to_url(self, html_path: Path) -> str:
        """Convert snapshot path to d20pfsrd.com URL"""
        path_str = str(html_path)
        path_str = path_str.replace("\\", "/")  # Windows compatibility
        
        if "snapshots/" in path_str:
            path_str = path_str.split("snapshots/", 1)[1]
        
        if path_str.endswith("/index.html"):
            path_str = path_str[:-11]  # Remove /index.html
        elif path_str.endswith(".html"):
            path_str = path_str[:-5]  # Remove .html
        
        return f"https://www.d20pfsrd.com/{path_str}/"
    
    def _detect_class_type(self, source_url: str) -> str:
        """
        Detect whether this is a regular class, archetype, or prestige class.
        
        Args:
            source_url: URL of the class page
        
        Returns:
            "class", "archetype", or "prestige_class"
        """
        url_lower = source_url.lower()
        
        # Check for prestige class first (most specific)
        if "/prestige-classes/" in url_lower:
            return "prestige_class"
        
        # Check for archetype
        if "/archetypes/" in url_lower:
            return "archetype"
        
        # Default to regular class
        return "class"
    
    def _parse_class_from_article(self, article: Tag, source_url: str) -> Optional[ClassData]:
        """
        Parse class data from article content.
        
        Structure:
        <h1>Class Name</h1>
        <div>...</div> (skip divs)
        <p>Description</p>
        <p><b>Role</b>: text</p>
        <p><b>Hit Die</b>: text</p>
        ...
        <h3><span id="class_skills">Class Skills</span></h3>
        <p>skill list</p>
        <p><b>Skill Ranks Per Level</b>: value</p>
        <table>...</table> (progression table)
        <h3><span id="class_features">Class Features</span></h3>
        <h4>Feature Name</h4>
        <p>feature description</p>
        """
        # Find h1 for class name
        h1 = article.find("h1")
        if not h1:
            return None
        
        class_name = h1.get_text(strip=True)
        
        # Detect class type from URL
        class_type = self._detect_class_type(source_url)
        
        # Initialize class data
        class_data = ClassData(
            name=class_name,
            description="",
            class_type=class_type,
            source_url=source_url
        )
        
        # Parse description and header fields
        self._parse_header_section(h1, class_data)
        
        # Parse class skills section
        self._parse_class_skills(article, class_data)
        
        # Parse progression table
        self._parse_progression_table(article, class_data)
        
        # Parse spells known table (for spellcasters)
        self._parse_spells_known_table(article, class_data)
        
        # Parse class features
        self._parse_class_features(article, class_data)
        
        # Parse favored class bonuses if present
        self._parse_favored_class_bonuses(article, class_data)
        
        # Validate: skip non-class pages (bloodlines, etc.) but keep archetypes
        # A real class or prestige class must have hit_die AND progression_table
        # Archetypes are exceptions - they modify base classes so lack these
        if class_data.class_type == "archetype":
            # Archetypes are always valid
            return class_data
        
        # For regular classes and prestige classes, require essential fields
        if not class_data.hit_die or not class_data.progression_table:
            return None  # Filter out bloodlines and other non-class pages
        
        return class_data
    
    def _parse_header_section(self, h1: Tag, class_data: ClassData):
        """
        Parse description and header fields (Role, Hit Die, etc.)
        
        Skips div tags, finds first p for description, then parses
        subsequent p tags with <b> field names until hitting class_skills.
        """
        current = h1.find_next_sibling()
        description_found = False
        
        while current:
            # Stop at class skills section
            if current.name == "h3":
                span = current.find("span", {"id": "class_skills"})
                if span:
                    break
            
            # Skip div tags at same level as h1
            if current.name == "div":
                current = current.find_next_sibling()
                continue
            
            # Process paragraph tags
            if current.name == "p":
                bold = current.find("b")
                
                if not description_found and not bold:
                    # First paragraph without bold is the description
                    class_data.description = self._clean_text(current.get_text())
                    description_found = True
                
                elif bold:
                    # Extract field name and content
                    field_name = bold.get_text(strip=True).lower()
                    # Remove trailing colon
                    field_name = field_name.rstrip(":")
                    
                    # Normalize field name
                    normalized_field = self.field_mapping.get(field_name)
                    
                    if normalized_field:
                        # Extract content after the bold tag
                        content = self._extract_field_content(current, bold)
                        # Remove leading colon if present
                        if content.startswith(":"):
                            content = content[1:].strip()
                        
                        # Set the field
                        setattr(class_data, normalized_field, content)
            
            # Move to next sibling
            current = current.find_next_sibling()
    
    def _parse_class_skills(self, article: Tag, class_data: ClassData):
        """
        Parse class skills section.
        
        <h3><span id="class_skills">Class Skills</span></h3>
        <p>skill, skill, skill</p>
        <p><b>Skill Ranks Per Level</b>: value</p>
        """
        # Find class_skills span
        skills_span = article.find("span", {"id": "class_skills"})
        if not skills_span:
            return
        
        # Get the h3 parent
        h3 = skills_span.find_parent("h3")
        if not h3:
            return
        
        # Next p should have skill list
        skills_p = h3.find_next_sibling("p")
        if skills_p:
            # Extract skills - they're usually comma-separated
            skills_text = skills_p.get_text()
            # Remove any bold tags for "Skill Ranks Per Level"
            if skills_p.find("b"):
                # This p has the skill ranks, not the skills
                # Skills must be in a previous element or inline
                pass
            else:
                # Parse comma-separated skills
                skills = [s.strip() for s in skills_text.split(",")]
                # Clean up any extra text
                skills = [s for s in skills if s and not s.lower().startswith("skill ranks")]
                class_data.class_skills = skills
        
        # Find skill ranks per level
        current = h3.find_next_sibling()
        while current and current.name == "p":
            bold = current.find("b")
            if bold:
                field_text = bold.get_text(strip=True).lower()
                if "skill ranks per level" in field_text:
                    content = self._extract_field_content(current, bold)
                    if content.startswith(":"):
                        content = content[1:].strip()
                    class_data.skill_ranks_per_level = content
                    break
            current = current.find_next_sibling()
    
    def _parse_progression_table(self, article: Tag, class_data: ClassData):
        """
        Parse class progression table.
        
        Columns in <th>, rows in <tr> with <td>
        """
        # Find table (usually has "Table:" in caption or nearby text)
        tables = article.find_all("table")
        
        for table in tables:
            # Check if this is a progression table (has "Level" or "Base Attack Bonus" columns)
            headers = table.find_all("th")
            if not headers:
                continue
            
            header_texts = [th.get_text(strip=True) for th in headers]
            
            # Look for level-based progression indicators
            if any(h.lower() in ["level", "base attack bonus", "fort save", "ref save", "will save"] 
                   for h in header_texts):
                
                # This is likely the progression table
                columns = header_texts
                rows = []
                
                # Extract rows
                for tr in table.find_all("tr"):
                    cells = tr.find_all("td")
                    if cells:
                        row_data = [td.get_text(strip=True) for td in cells]
                        rows.append(row_data)
                
                class_data.progression_table = {
                    "columns": columns,
                    "rows": rows
                }
                break  # Only take the first progression table
    
    def _parse_spells_known_table(self, article: Tag, class_data: ClassData):
        """
        Parse spells known table (for spellcasting classes).
        
        Look for tables with captions containing "Spells Known"
        """
        tables = article.find_all("table")
        
        for table in tables:
            # Check caption for "Spells Known"
            caption = table.find("caption")
            if caption and "spells known" in caption.get_text().lower():
                # Extract headers
                headers = [th.get_text(strip=True) for th in table.find_all("th")]
                
                # Extract rows
                rows = []
                for tr in table.find_all("tr"):
                    cells = tr.find_all("td")
                    if cells:
                        row_data = [td.get_text(strip=True) for td in cells]
                        rows.append(row_data)
                
                class_data.spells_known_table = {
                    "columns": headers,
                    "rows": rows
                }
                return  # Found it, done
    
    def _parse_class_features(self, article: Tag, class_data: ClassData):
        """
        Parse class features section.
        
        <h3><span id="class_features">Class Features</span></h3>
        <h4>Feature Name</h4>
        <p>Feature description</p>
        <h4>Another Feature</h4>
        <p>Description</p>
        """
        # Find class_features span
        features_span = article.find("span", {"id": "class_features"})
        if not features_span:
            return
        
        # Get the h3 parent
        h3 = features_span.find_parent("h3")
        if not h3:
            return
        
        # Parse features until we hit h2 (next major section like favored class bonuses), archetypes, or copyright
        # Use find_next() instead of find_next_sibling() to traverse entire tree
        current = h3.find_next()
        current_feature_name = None
        current_feature_content = []
        
        while current:
            # Stop at h2 ONLY if it's favored class bonuses or archetypes
            if current.name == "h2":
                text_lower = current.get_text().lower()
                if "favored class" in text_lower or "archetype" in text_lower:
                    break
            
            # Stop at h3/h4 archetypes headers
            if current.name in ["h3", "h4"]:
                if "archetype" in current.get_text().lower():
                    break
            
            # Only stop at copyright div (section15), not other divs
            if current.name == "div" and "section15" in current.get("class", []):
                break
            
            # H4 is a feature name
            if current.name == "h4":
                # Save previous feature if exists
                if current_feature_name and current_feature_content:
                    class_data.class_features[current_feature_name] = " ".join(current_feature_content)
                
                # Start new feature
                current_feature_name = current.get_text(strip=True)
                current_feature_content = []
            
            # H3 subsections are ALL feature names within class features section
            # The h2 check above already handles section boundaries
            elif current.name == "h3":
                # Save previous feature if exists
                if current_feature_name and current_feature_content:
                    class_data.class_features[current_feature_name] = " ".join(current_feature_content)
                
                # Start new feature with h3 as name
                current_feature_name = current.get_text(strip=True)
                current_feature_content = []
            
            # P is feature content
            elif current.name == "p" and current_feature_name:
                text = self._clean_text(current.get_text())
                if text:
                    current_feature_content.append(text)
            
            current = current.find_next()
        
        # Save last feature
        if current_feature_name and current_feature_content:
            class_data.class_features[current_feature_name] = " ".join(current_feature_content)
    
    def _parse_favored_class_bonuses(self, article: Tag, class_data: ClassData):
        """
        Parse favored class bonuses table if present.
        
        This is optional and may not be in all class pages.
        """
        # Look for span with id="favored_class_bonuses" first (most reliable)
        favored_span = article.find("span", {"id": "favored_class_bonuses"})
        if favored_span:
            # Get parent header (could be h2, h3, h4, or h5)
            header = favored_span.find_parent(["h2", "h3", "h4", "h5"])
            if header:
                # Find next table (might not be immediate sibling)
                current = header.find_next()
                while current:
                    if current.name == "table":
                        # Parse similar to progression table
                        headers = [th.get_text(strip=True) for th in current.find_all("th")]
                        rows = []
                        
                        for tr in current.find_all("tr"):
                            cells = tr.find_all("td")
                            if cells:
                                row_data = [td.get_text(strip=True) for td in cells]
                                rows.append(row_data)
                        
                        class_data.favored_class_bonuses = {
                            "columns": headers,
                            "rows": rows
                        }
                        return
                    
                    # Stop if we hit another section header
                    if current.name in ["h2", "h3", "h4", "h5"]:
                        break
                    
                    current = current.find_next()
                return
        
        # Fallback: look for "Favored Class" heading text (check h2 as well)
        for header in article.find_all(["h2", "h3", "h4", "h5"]):
            if "favored class" in header.get_text().lower():
                # Find next table (might not be immediate sibling)
                current = header.find_next()
                while current:
                    if current.name == "table":
                        # Parse similar to progression table
                        headers = [th.get_text(strip=True) for th in current.find_all("th")]
                        rows = []
                        
                        for tr in current.find_all("tr"):
                            cells = tr.find_all("td")
                            if cells:
                                row_data = [td.get_text(strip=True) for td in cells]
                                rows.append(row_data)
                        
                        class_data.favored_class_bonuses = {
                            "columns": headers,
                            "rows": rows
                        }
                        return
                    
                    # Stop if we hit another section header
                    if current.name in ["h2", "h3", "h4", "h5"]:
                        break
                    
                    current = current.find_next()
                break
        
        # Second fallback: look for table with caption containing "Favored Class Bonuses"
        # (Wizard page uses this format - no heading, just table with caption)
        for table in article.find_all("table"):
            caption = table.find("caption")
            if caption and "favored class" in caption.get_text().lower():
                # Parse the table directly
                headers = [th.get_text(strip=True) for th in table.find_all("th")]
                rows = []
                
                for tr in table.find_all("tr"):
                    cells = tr.find_all("td")
                    if cells:
                        row_data = [td.get_text(strip=True) for td in cells]
                        rows.append(row_data)
                
                class_data.favored_class_bonuses = {
                    "columns": headers,
                    "rows": rows
                }
                return
    
    def _extract_field_content(self, paragraph: Tag, bold_tag: Tag) -> str:
        """
        Extract text content after bold tag in paragraph.
        """
        content_parts = []
        
        # Start after the bold tag
        for sibling in bold_tag.next_siblings:
            if isinstance(sibling, str):
                content_parts.append(sibling)
            else:
                content_parts.append(sibling.get_text())
        
        content = "".join(content_parts)
        content = self._clean_text(content)
        
        return content
    
    def _clean_text(self, text: str) -> str:
        """Clean extracted text"""
        # Remove extra whitespace
        text = re.sub(r"\s+", " ", text)
        text = text.strip()
        return text
    
    def batch_process_classes(
        self,
        input_dir: Path,
        output_dir: Path,
        verbose: bool = True
    ) -> dict:
        """
        Process all class HTML files in a directory tree.
        
        Args:
            input_dir: Root directory containing HTML snapshots
            output_dir: Directory to write JSON files
            verbose: Print progress
        
        Returns:
            Statistics dict
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Find all HTML files
        html_files = list(input_dir.rglob("index.html"))
        
        if verbose:
            print(f"Found {len(html_files)} HTML files to process")
        
        stats = {
            "total_files": len(html_files),
            "classes_extracted": 0,
            "files_processed": 0,
            "files_skipped": 0,
            "errors": 0,
        }
        
        for i, html_path in enumerate(html_files, 1):
            if verbose:
                relative_path = html_path.relative_to(input_dir)
                print(f"[{i}/{len(html_files)}] Processing {relative_path}...", end=" ")
            
            try:
                class_data = self.parse_file(html_path)
                
                if not class_data:
                    if verbose:
                        print("⚠️  Skipped (no class data found)")
                    stats["files_skipped"] += 1
                    continue
                
                # Skip if no description (likely index page)
                if not class_data.description:
                    if verbose:
                        print("⚠️  Skipped (no description)")
                    stats["files_skipped"] += 1
                    continue
                
                # Create subdirectory based on class_type
                type_dir = output_dir / class_data.class_type
                type_dir.mkdir(parents=True, exist_ok=True)
                
                # Generate filename from class name
                filename = self._generate_filename(class_data.name) + ".json"
                output_path = type_dir / filename
                
                # Write JSON
                with open(output_path, "w", encoding="utf-8") as f:
                    json.dump(asdict(class_data), f, indent=2, ensure_ascii=False)
                
                stats["classes_extracted"] += 1
                stats["files_processed"] += 1
                
                if verbose:
                    print(f"✅ {class_data.name} ({class_data.class_type})")
            
            except Exception as e:
                if verbose:
                    print(f"❌ Error: {e}")
                stats["errors"] += 1
        
        if verbose:
            print("\n" + "=" * 60)
            print("Batch Processing Complete")
            print("=" * 60)
            print(f"Total files: {stats['total_files']}")
            print(f"Files processed: {stats['files_processed']}")
            print(f"Classes extracted: {stats['classes_extracted']}")
            print(f"Files skipped: {stats['files_skipped']}")
            print(f"Errors: {stats['errors']}")
        
        return stats
    
    def _generate_filename(self, class_name: str) -> str:
        """Generate filesystem-safe filename from class name"""
        # Convert to lowercase
        filename = class_name.lower()
        
        # Replace spaces and special chars with hyphens
        filename = re.sub(r"[^\w\s-]", "", filename)
        filename = re.sub(r"[-\s]+", "-", filename)
        
        # Remove leading/trailing hyphens
        filename = filename.strip("-")
        
        return filename


def main():
    """CLI entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Parse d20pfsrd.com class HTML into structured JSON")
    parser.add_argument("input", type=Path, help="Input HTML file or directory")
    parser.add_argument("--batch", action="store_true", help="Batch process directory")
    parser.add_argument("--output-dir", type=Path, default=Path("classes"), help="Output directory for JSON files")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output")
    
    args = parser.parse_args()
    
    parser_obj = ClassParser()
    
    if args.batch:
        # Batch mode
        stats = parser_obj.batch_process_classes(
            args.input,
            args.output_dir,
            verbose=not args.quiet
        )
        
        # Exit with error code if errors occurred
        if stats["errors"] > 0:
            exit(1)
    
    else:
        # Single file mode
        if not args.input.is_file():
            print(f"Error: {args.input} is not a file")
            exit(1)
        
        try:
            class_data = parser_obj.parse_file(args.input)
            
            if not class_data:
                print("No class data found in file")
                exit(1)
            
            print(json.dumps(asdict(class_data), indent=2, ensure_ascii=False))
        
        except Exception as e:
            print(f"Error parsing file: {e}")
            import traceback
            traceback.print_exc()
            exit(1)


if __name__ == "__main__":
    main()

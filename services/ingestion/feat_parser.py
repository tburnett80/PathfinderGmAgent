#!/usr/bin/env python3
"""
Feat Parser for d20pfsrd.com HTML Snapshots

Extracts structured feat data from crawled HTML pages and outputs canonical JSON.
"""

from __future__ import annotations
import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional
from bs4 import BeautifulSoup, Tag


@dataclass
class FeatData:
    """Structured feat data"""
    name: str
    description: str
    prerequisites: str = ""
    benefit: str = ""
    normal: str = ""
    special: str = ""
    level_increase: str = ""
    source_url: str = ""


class FeatParser:
    """Parser for d20pfsrd.com feat pages"""
    
    def __init__(self):
        # Field names to extract (case-insensitive, with optional (s) pluralization)
        self.field_names = {
            "prerequisite": "prerequisites",
            "prerequisites": "prerequisites",
            "benefit": "benefit",
            "benefits": "benefit",
            "normal": "normal",
            "special": "special",
            "level increase": "level_increase",
        }
    
    def parse_file(self, html_path: Path) -> list[FeatData]:
        """
        Parse a feat HTML file into structured data.
        
        Args:
            html_path: Path to HTML file
        
        Returns:
            List of FeatData (usually 1, but some pages have multiple feats)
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
        
        # Parse feat(s) from article
        feats = self._parse_feats_from_article(article, source_url)
        
        return feats
    
    def _extract_canonical_url(self, soup: BeautifulSoup) -> str:
        """Extract canonical URL from link tag"""
        canonical = soup.find("link", {"rel": "canonical"})
        if canonical and canonical.get("href"):
            return canonical["href"]
        return ""
    
    def _path_to_url(self, html_path: Path) -> str:
        """Convert snapshot path to d20pfsrd.com URL"""
        # Remove snapshots/ prefix and /index.html suffix
        path_str = str(html_path)
        path_str = path_str.replace("\\", "/")  # Windows compatibility
        
        if "snapshots/" in path_str:
            path_str = path_str.split("snapshots/", 1)[1]
        
        if path_str.endswith("/index.html"):
            path_str = path_str[:-11]  # Remove /index.html
        elif path_str.endswith(".html"):
            path_str = path_str[:-5]  # Remove .html
        
        return f"https://www.d20pfsrd.com/{path_str}/"
    
    def _parse_feats_from_article(self, article: Tag, source_url: str) -> list[FeatData]:
        """
        Parse feat(s) from article content.
        
        Some pages have multiple feats listed sequentially.
        """
        feats = []
        
        # Find all h1 tags (each is a feat name)
        h1_tags = article.find_all("h1")
        
        for h1 in h1_tags:
            try:
                feat = self._parse_single_feat(h1, source_url)
                if feat:
                    feats.append(feat)
            except Exception as e:
                print(f"Warning: Failed to parse feat from h1 '{h1.get_text(strip=True)}': {e}")
        
        return feats
    
    def _parse_single_feat(self, h1_tag: Tag, source_url: str) -> Optional[FeatData]:
        """
        Parse a single feat starting from its h1 tag.
        
        Structure:
        <h1>Feat Name</h1>
        <p>Description text</p>
        <p><b>Prerequisites</b>: text</p>
        <p><b>Benefit</b>: text</p>
        ...
        <div class="section15"> (stop here)
        """
        # Extract feat name
        name = h1_tag.get_text(strip=True)
        
        # Initialize feat data
        feat = FeatData(
            name=name,
            description="",
            source_url=source_url
        )
        
        # Parse subsequent paragraphs
        current = h1_tag.find_next_sibling()
        description_found = False
        
        while current:
            # Stop at section15 copyright notice
            if current.name == "div":
                if "section15" in current.get("class", []):
                    break
                if current.get_text(strip=True).startswith("Section 15: Copyright Notice"):
                    break
            
            # Process paragraph tags
            if current.name == "p":
                bold = current.find("b")
                
                if not description_found and not bold:
                    # First paragraph without bold is the description
                    feat.description = self._clean_text(current.get_text())
                    description_found = True
                
                elif bold:
                    # Extract field name and content
                    field_name = bold.get_text(strip=True).lower()
                    # Remove trailing colon and (s) pluralization
                    field_name = field_name.rstrip(":").rstrip("(s)").strip()
                    
                    # Normalize field name
                    normalized_field = self.field_names.get(field_name)
                    
                    if normalized_field:
                        # Extract content after the bold tag
                        content = self._extract_field_content(current, bold)
                        
                        # Check if content continues in next paragraphs (no bold tag)
                        next_p = current.find_next_sibling("p")
                        while next_p and not next_p.find("b"):
                            content += " " + self._clean_text(next_p.get_text())
                            next_p = next_p.find_next_sibling("p")
                        
                        # Set the field
                        setattr(feat, normalized_field, content.strip())
            
            # Move to next sibling
            current = current.find_next_sibling()
        
        # Validate feat (must have at least name, description, and either prerequisites or benefit)
        # This filters out index/category pages that just have introductory text
        if not feat.name or not feat.description:
            return None
        
        if not feat.prerequisites and not feat.benefit:
            # Skip index pages - real feats have at least one of these
            return None
        
        return feat
    
    def _extract_field_content(self, paragraph: Tag, bold_tag: Tag) -> str:
        """
        Extract text content after bold tag in paragraph.
        
        Handles patterns like:
        - <p><b>Field</b>: content</p>
        - <p><b>Field</b> content</p>
        """
        # Get all text after the bold tag
        content_parts = []
        
        # Start after the bold tag
        for sibling in bold_tag.next_siblings:
            if isinstance(sibling, str):
                content_parts.append(sibling)
            else:
                content_parts.append(sibling.get_text())
        
        content = "".join(content_parts)
        
        # Clean up
        content = self._clean_text(content)
        
        # Remove leading colon if present
        if content.startswith(":"):
            content = content[1:].strip()
        
        return content
    
    def _clean_text(self, text: str) -> str:
        """Clean extracted text"""
        # Remove extra whitespace
        text = re.sub(r"\s+", " ", text)
        text = text.strip()
        return text
    
    def batch_process_feats(
        self,
        input_dir: Path,
        output_dir: Path,
        verbose: bool = True
    ) -> dict:
        """
        Process all feat HTML files in a directory tree.
        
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
            "feats_extracted": 0,
            "files_processed": 0,
            "files_skipped": 0,
            "errors": 0,
        }
        
        for i, html_path in enumerate(html_files, 1):
            if verbose:
                relative_path = html_path.relative_to(input_dir)
                print(f"[{i}/{len(html_files)}] Processing {relative_path}...", end=" ")
            
            try:
                feats = self.parse_file(html_path)
                
                if not feats:
                    if verbose:
                        print("⚠️  Skipped (no feats found)")
                    stats["files_skipped"] += 1
                    continue
                
                # Save each feat to individual JSON file
                for feat in feats:
                    # Skip feats with no description (likely index pages)
                    if not feat.description:
                        continue
                    
                    # Generate filename from feat name
                    filename = self._generate_filename(feat.name) + ".json"
                    output_path = output_dir / filename
                    
                    # Write JSON
                    with open(output_path, "w", encoding="utf-8") as f:
                        json.dump(asdict(feat), f, indent=2, ensure_ascii=False)
                    
                    stats["feats_extracted"] += 1
                
                stats["files_processed"] += 1
                
                if verbose:
                    print(f"✅ {len(feats)} feat(s)")
            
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
            print(f"Feats extracted: {stats['feats_extracted']}")
            print(f"Files skipped: {stats['files_skipped']}")
            print(f"Errors: {stats['errors']}")
        
        return stats
    
    def _generate_filename(self, feat_name: str) -> str:
        """Generate filesystem-safe filename from feat name"""
        # Convert to lowercase
        filename = feat_name.lower()
        
        # Replace spaces and special chars with hyphens
        filename = re.sub(r"[^\w\s-]", "", filename)
        filename = re.sub(r"[-\s]+", "-", filename)
        
        # Remove leading/trailing hyphens
        filename = filename.strip("-")
        
        return filename


def main():
    """CLI entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Parse d20pfsrd.com feat HTML into structured JSON")
    parser.add_argument("input", type=Path, help="Input HTML file or directory")
    parser.add_argument("--batch", action="store_true", help="Batch process directory")
    parser.add_argument("--output-dir", type=Path, default=Path("feats"), help="Output directory for JSON files")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output")
    
    args = parser.parse_args()
    
    parser_obj = FeatParser()
    
    if args.batch:
        # Batch mode
        stats = parser_obj.batch_process_feats(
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
            feats = parser_obj.parse_file(args.input)
            
            if not feats:
                print("No feats found in file")
                exit(1)
            
            for feat in feats:
                print(json.dumps(asdict(feat), indent=2, ensure_ascii=False))
        
        except Exception as e:
            print(f"Error parsing file: {e}")
            import traceback
            traceback.print_exc()
            exit(1)


if __name__ == "__main__":
    main()

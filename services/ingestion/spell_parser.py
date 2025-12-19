#!/usr/bin/env python3
"""
Spell Parser for d20pfsrd.com

Extracts spell data from HTML snapshots using structured parsing logic.
Handles both regular spells and mythic spell variants.
"""

import json
import re
from pathlib import Path
from typing import Optional, Union
from dataclasses import dataclass, asdict

from bs4 import BeautifulSoup, Tag


@dataclass
class SpellData:
    """Structured spell data"""
    name: str
    school: str
    level: str
    casting: str
    effect: Union[str, dict]  # Can be dict with parsed subsections
    description: str
    source_url: Optional[str] = None
    is_mythic: bool = False
    mythic_augmented: Optional[str] = None


class SpellParser:
    """
    Parses spell pages from d20pfsrd.com snapshots.
    """
    
    # Effect subsection keywords
    EFFECT_KEYWORDS = [
        'Range',
        'Targets',
        'Target',
        'Area',
        'Duration',
        'Saving Throw',
        'Spell Resistance'
    ]
    
    def _parse_effect_section(self, effect_text: str) -> dict:
        """
        Parse effect text into structured subsections.
        
        Args:
            effect_text: Raw effect text
        
        Returns:
            Dict with keys: Range, Targets, Duration, Saving Throw, Spell Resistance
        """
        effect_dict = {}
        
        # Create regex pattern to split on keywords
        # Pattern matches keyword at start or after whitespace
        pattern = r'\b(' + '|'.join(re.escape(kw) for kw in self.EFFECT_KEYWORDS) + r')\b'
        
        # Split text and keep delimiters
        parts = re.split(pattern, effect_text)
        
        # Process parts: [text_before, keyword1, value1, keyword2, value2, ...]
        current_key = None
        for part in parts:
            part = part.strip()
            if not part:
                continue
            
            # Check if this is a keyword
            if part in self.EFFECT_KEYWORDS:
                current_key = part
            elif current_key:
                # This is the value for the current keyword
                effect_dict[current_key] = part
                current_key = None
        
        return effect_dict
    
    def parse_file(self, html_path: Path) -> list[SpellData]:
        """
        Parse a spell HTML file.
        
        Args:
            html_path: Path to index.html file
        
        Returns:
            List of SpellData objects (regular spell + mythic variant if present)
        """
        html = html_path.read_text(encoding='utf-8')
        soup = BeautifulSoup(html, 'html.parser')
        
        # Reconstruct URL from file path
        # services/ingestion/snapshots/magic/all-spells/b/break/index.html
        # -> https://www.d20pfsrd.com/magic/all-spells/b/break/
        source_url = self._path_to_url(html_path)
        
        spells = []
        
        # Find article content
        article_div = soup.find('div', id='article-content', class_='article-content')
        if not article_div:
            print(f"[SpellParser] No article-content div found in {html_path}")
            return []
        
        # Parse main spell
        spell = self._parse_spell_section(article_div, source_url)
        if spell:
            spells.append(spell)
        
        # Check for mythic variant
        mythic_span = article_div.find('span', id='mythic')
        if mythic_span:
            mythic_spell = self._parse_mythic_section(article_div, mythic_span, source_url)
            if mythic_spell:
                spells.append(mythic_spell)
        
        return spells
    
    def _path_to_url(self, html_path: Path) -> str:
        """
        Convert snapshot file path to original d20pfsrd.com URL.
        
        Args:
            html_path: Path like services/ingestion/snapshots/magic/all-spells/b/break/index.html
        
        Returns:
            URL like https://www.d20pfsrd.com/magic/all-spells/b/break/
        """
        # Convert to string and normalize
        path_str = str(html_path)
        
        # Remove snapshot prefix
        if 'snapshots/' in path_str:
            url_path = path_str.split('snapshots/', 1)[1]
        else:
            # Fallback if not in snapshots directory
            url_path = path_str
        
        # Remove index.html
        if url_path.endswith('/index.html'):
            url_path = url_path[:-11]  # Remove '/index.html'
        elif url_path.endswith('index.html'):
            url_path = url_path[:-10]  # Remove 'index.html'
        
        # Ensure trailing slash
        if not url_path.endswith('/'):
            url_path += '/'
        
        return f"https://www.d20pfsrd.com/{url_path}"
    
    def _parse_spell_section(self, article_div: Tag, source_url: str) -> Optional[SpellData]:
        """
        Parse the main (non-mythic) spell section.
        
        Args:
            article_div: BeautifulSoup Tag for article-content div
            source_url: URL of the source page
        
        Returns:
            SpellData object or None if parsing fails
        """
        try:
            # Find first H1 tag for title
            h1 = article_div.find('h1')
            if not h1:
                print("[SpellParser] No H1 title found")
                return None
            title = h1.get_text().strip()
            
            # Find School paragraph (next <p> with <b>School</b>)
            school_p = article_div.find('p', string=lambda x: x and 'School' in x if isinstance(x, str) else False)
            if not school_p:
                # Alternative: look for <b>School</b> inside a <p>
                school_b = article_div.find('b', string=lambda x: x and 'School' in x if isinstance(x, str) else False)
                if school_b:
                    school_p = school_b.find_parent('p')
            
            school = ""
            level = ""
            if school_p:
                # Extract school (after "School")
                text = school_p.get_text()
                if 'School' in text:
                    school = text.split('School')[1].split(';')[0].strip()
                
                # Extract level (after "Level")
                if 'Level' in text:
                    level = text.split('Level')[1].strip()
            
            # Find CASTING section
            casting_divider = article_div.find('p', class_='divider', string=lambda x: x and 'CASTING' in x if isinstance(x, str) else False)
            casting = ""
            if casting_divider:
                casting_p = casting_divider.find_next_sibling('p')
                if casting_p:
                    casting = casting_p.get_text().strip()
            
            # Find EFFECT section
            effect_divider = article_div.find('p', class_='divider', string=lambda x: x and 'EFFECT' in x if isinstance(x, str) else False)
            effect = {}
            if effect_divider:
                effect_p = effect_divider.find_next_sibling('p')
                if effect_p:
                    effect_text = effect_p.get_text().strip()
                    effect = self._parse_effect_section(effect_text)
            
            # Find DESCRIPTION section
            desc_divider = article_div.find('p', class_='divider', string=lambda x: x and 'DESCRIPTION' in x if isinstance(x, str) else False)
            description = ""
            if desc_divider:
                desc_p = desc_divider.find_next_sibling('p')
                if desc_p:
                    description = desc_p.get_text().strip()
            
            return SpellData(
                name=title,
                school=school,
                level=level,
                casting=casting,
                effect=effect,
                description=description,
                source_url=source_url,
                is_mythic=False
            )
            
        except Exception as e:
            print(f"[SpellParser] Error parsing main spell: {e}")
            return None
    
    def _parse_mythic_section(self, article_div: Tag, mythic_span: Tag, source_url: str) -> Optional[SpellData]:
        """
        Parse the mythic spell variant section.
        
        Args:
            article_div: BeautifulSoup Tag for article-content div
            mythic_span: <span id="mythic"> tag
            source_url: URL of the source page
        
        Returns:
            SpellData object or None if parsing fails
        """
        try:
            # Find the H4 containing the mythic span
            h4 = mythic_span.find_parent('h4')
            if not h4:
                print("[SpellParser] No H4 parent for mythic span")
                return None
            
            # Find source paragraph (<p class="source">)
            source_p = h4.find_next('p', class_='source')
            source = ""
            if source_p:
                source = source_p.get_text().strip()
            
            # Next <p> = Augmented text
            augmented_p = source_p.find_next_sibling('p') if source_p else h4.find_next('p')
            augmented = ""
            if augmented_p and 'class' not in augmented_p.attrs:
                augmented = augmented_p.get_text().strip()
            
            # Next <h4> = mythic spell name
            name_h4 = augmented_p.find_next('h4') if augmented_p else h4.find_next('h4')
            name = ""
            if name_h4:
                name = name_h4.get_text().strip()
            
            # Next <p> = source (again)
            mythic_source_p = name_h4.find_next('p') if name_h4 else None
            
            # Next <p> = schools
            school_p = mythic_source_p.find_next_sibling('p') if mythic_source_p else None
            school = ""
            level = ""
            if school_p:
                text = school_p.get_text()
                if 'School' in text:
                    school = text.split('School')[1].split(';')[0].strip()
                if 'Level' in text:
                    level = text.split('Level')[1].strip()
            
            # Find CASTING divider
            current = school_p
            casting = ""
            while current:
                current = current.find_next_sibling()
                if current and current.name == 'p' and 'divider' in current.get('class', []):
                    if 'CASTING' in current.get_text():
                        casting_p = current.find_next_sibling('p')
                        if casting_p:
                            casting = casting_p.get_text().strip()
                        break
            
            # Find EFFECT divider
            current = school_p
            effect = {}
            while current:
                current = current.find_next_sibling()
                if current and current.name == 'p' and 'divider' in current.get('class', []):
                    if 'EFFECT' in current.get_text():
                        effect_p = current.find_next_sibling('p')
                        if effect_p:
                            effect_text = effect_p.get_text().strip()
                            effect = self._parse_effect_section(effect_text)
                        break
            
            # Find DESCRIPTION divider
            current = school_p
            description = ""
            while current:
                current = current.find_next_sibling()
                if current and current.name == 'p' and 'divider' in current.get('class', []):
                    if 'DESCRIPTION' in current.get_text():
                        desc_p = current.find_next_sibling('p')
                        if desc_p:
                            description = desc_p.get_text().strip()
                        break
            
            return SpellData(
                name=name,
                school=school,
                level=level,
                casting=casting,
                effect=effect,
                description=description,
                source_url=source_url,
                is_mythic=True,
                mythic_augmented=augmented
            )
            
        except Exception as e:
            print(f"[SpellParser] Error parsing mythic spell: {e}")
            return None
    
    def parse_and_export_json(self, html_path: Path, output_path: Optional[Path] = None) -> str:
        """
        Parse spell HTML and export as JSON.
        
        Args:
            html_path: Path to index.html file
            output_path: Optional path for JSON output (default: same dir as HTML)
        
        Returns:
            JSON string
        """
        spells = self.parse_file(html_path)
        
        # Convert to dict format
        spells_dict = [asdict(spell) for spell in spells]
        
        # Pretty print JSON
        json_str = json.dumps(spells_dict, indent=2)
        
        # Save to file if path provided
        if output_path:
            output_path.write_text(json_str, encoding='utf-8')
            print(f"[SpellParser] Exported to {output_path}")
        
        return json_str


def batch_process_spells(
    input_dir: Path,
    output_dir: Path,
    verbose: bool = True
) -> dict:
    """
    Batch process all spell HTML files in a directory tree.
    
    Args:
        input_dir: Root directory containing spell snapshots
        output_dir: Directory to save structured JSON files
        verbose: Print progress messages
    
    Returns:
        Dict with processing statistics
    """
    parser = SpellParser()
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Find all index.html files
    html_files = list(input_dir.rglob("index.html"))
    
    stats = {
        "total_files": len(html_files),
        "parsed_spells": 0,
        "failed_files": 0,
        "mythic_spells": 0,
        "errors": []
    }
    
    for i, html_path in enumerate(html_files, 1):
        if verbose:
            print(f"[{i}/{len(html_files)}] Processing {html_path.parent.name}...", end=" ")
        
        try:
            spells = parser.parse_file(html_path)
            
            if not spells:
                if verbose:
                    print("⚠️  No spells found")
                stats["failed_files"] += 1
                continue
            
            # Save each spell to its own JSON file
            for spell in spells:
                # Skip invalid spells (directory pages with no data)
                if not spell.school or not spell.level:
                    if verbose:
                        print(f"⚠️  Skipped '{spell.name}' (no school/level)")
                    continue
                
                # Create filename from spell name
                spell_name = spell.name.lower().replace(" ", "-").replace(",", "")
                # Add -mv suffix for mythic variants
                if spell.is_mythic:
                    spell_name = f"{spell_name}-mv"
                output_path = output_dir / f"{spell_name}.json"
                
                # Save as single-item array for consistency
                output_path.write_text(
                    json.dumps([asdict(spell)], indent=2),
                    encoding='utf-8'
                )
                
                stats["parsed_spells"] += 1
                if spell.is_mythic:
                    stats["mythic_spells"] += 1
            
            if verbose:
                print(f"✅ {len(spells)} spell(s)")
        
        except Exception as e:
            if verbose:
                print(f"❌ Error: {e}")
            stats["failed_files"] += 1
            stats["errors"].append({
                "file": str(html_path),
                "error": str(e)
            })
    
    return stats


def main():
    """Test the spell parser"""
    import sys
    import argparse
    
    parser_cli = argparse.ArgumentParser(
        description="Parse Pathfinder spell HTML into structured JSON"
    )
    parser_cli.add_argument(
        'input',
        help='Path to spell HTML file or directory for batch processing'
    )
    parser_cli.add_argument(
        '--batch',
        action='store_true',
        help='Batch process all HTML files in directory'
    )
    parser_cli.add_argument(
        '--output-dir',
        default='snapshots/spells',
        help='Output directory for batch processing (default: snapshots/spells)'
    )
    parser_cli.add_argument(
        '--quiet',
        action='store_true',
        help='Suppress progress messages'
    )
    
    args = parser_cli.parse_args()
    
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: {input_path} not found")
        return
    
    if args.batch:
        # Batch processing mode
        print("\n" + "="*60)
        print("BATCH SPELL PROCESSING")
        print("="*60)
        print(f"Input:  {input_path}")
        print(f"Output: {args.output_dir}")
        print("="*60 + "\n")
        
        stats = batch_process_spells(
            input_path,
            Path(args.output_dir),
            verbose=not args.quiet
        )
        
        print("\n" + "="*60)
        print("PROCESSING COMPLETE")
        print("="*60)
        print(f"Total files processed:  {stats['total_files']}")
        print(f"Spells extracted:       {stats['parsed_spells']}")
        print(f"  - Mythic variants:    {stats['mythic_spells']}")
        print(f"Failed files:           {stats['failed_files']}")
        
        if stats['errors'] and not args.quiet:
            print("\nErrors:")
            for error in stats['errors'][:10]:  # Show first 10
                print(f"  {error['file']}: {error['error']}")
            if len(stats['errors']) > 10:
                print(f"  ... and {len(stats['errors']) - 10} more")
    
    else:
        # Single file mode
        if not input_path.is_file():
            print(f"Error: {input_path} is not a file. Use --batch for directories.")
            return
        
        parser = SpellParser()
        json_output = parser.parse_and_export_json(input_path)
        
        print("\n" + "="*60)
        print("PARSED SPELL DATA")
        print("="*60)
        print(json_output)
        
        # Also save to JSON file
        output_path = input_path.parent / "parsed.json"
        parser.parse_and_export_json(input_path, output_path)


if __name__ == "__main__":
    main()

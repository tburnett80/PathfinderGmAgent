#!/usr/bin/env python3
"""
Bestiary Parser for d20pfsrd.com

Extracts creature stat blocks from HTML pages into structured JSON.

Usage:
    # Parse single file
    python bestiary_parser.py snapshots/bestiary/monster-list/magical-beasts/winter-wolf/index.html

    # Batch process all creatures
    python bestiary_parser.py snapshots/bestiary/ --batch --output-dir bestiary
"""

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional
import argparse
import json
import re

from bs4 import BeautifulSoup, Tag


@dataclass
class BestiaryData:
    """Structured creature stat block data"""
    name: str
    cr: str = ""  # Challenge Rating
    xp: str = ""
    race: str = ""  # e.g., "Duergar warrior 1"
    alignment: str = ""
    size: str = ""
    creature_type: str = ""
    subtypes: list[str] = field(default_factory=list)
    
    # Senses & Perception
    init: str = ""
    senses: str = ""
    perception: str = ""
    aura: str = ""
    
    # Defense
    ac: str = ""
    ac_details: str = ""  # "(+1 Dex, +7 natural, –1 size)"
    hp: str = ""
    hp_details: str = ""  # "(6d10+24)"
    fort: str = ""
    ref: str = ""
    will: str = ""
    defensive_abilities: str = ""
    dr: str = ""  # Damage Reduction
    immune: str = ""
    resist: str = ""
    sr: str = ""  # Spell Resistance
    weaknesses: str = ""
    
    # Offense
    speed: str = ""
    melee: list[str] = field(default_factory=list)
    ranged: list[str] = field(default_factory=list)
    space: str = ""
    reach: str = ""
    special_attacks: list[str] = field(default_factory=list)
    spell_like_abilities: str = ""
    spells_prepared: str = ""
    spells_known: str = ""
    
    # Statistics
    str_score: str = ""
    dex_score: str = ""
    con_score: str = ""
    int_score: str = ""
    wis_score: str = ""
    cha_score: str = ""
    base_atk: str = ""
    cmb: str = ""
    cmd: str = ""
    feats: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    racial_modifiers: str = ""
    languages: str = ""
    sq: str = ""  # Special Qualities
    
    # Ecology
    environment: str = ""
    organization: str = ""
    treasure: str = ""
    
    # Special Abilities (if any)
    special_abilities: dict[str, str] = field(default_factory=dict)
    
    # Description text
    description: str = ""
    
    # Metadata
    source_url: str = ""


class BestiaryParser:
    """Parser for d20pfsrd.com bestiary pages"""
    
    def __init__(self):
        pass
    
    def parse_file(self, html_path: Path) -> Optional[BestiaryData]:
        """
        Parse a bestiary HTML file into structured data.
        
        Args:
            html_path: Path to the HTML file
        
        Returns:
            BestiaryData instance or None if parsing fails
        """
        try:
            with open(html_path, 'r', encoding='utf-8') as f:
                soup = BeautifulSoup(f.read(), 'lxml')
            
            article = soup.find('article')
            if not article:
                return None
            
            # Build source URL from base tag
            base_tag = soup.find('base')
            source_url = base_tag['href'] if base_tag and base_tag.get('href') else str(html_path)
            
            return self._parse_creature_from_article(article, source_url)
            
        except Exception as e:
            print(f"Error parsing {html_path}: {e}")
            return None
    
    def _parse_creature_from_article(self, article: Tag, source_url: str) -> Optional[BestiaryData]:
        """Extract creature data from article tag"""
        
        # Get creature name from h1
        h1 = article.find('h1')
        if not h1:
            return None
        
        name = h1.get_text(strip=True)
        
        # Initialize data
        creature = BestiaryData(name=name, source_url=source_url)
        
        # Get description (first <p> with class="description" or after h1)
        desc_p = article.find('p', class_='description')
        if desc_p:
            creature.description = desc_p.get_text(strip=True)
        
        # Get CR from <p class="title">
        title_p = article.find('p', class_='title')
        if title_p:
            title_text = title_p.get_text()
            # Extract CR from "Winter Wolf (CR 5)" or "Duergar CR 1/3" or "Duergar <span>CR 1/3</span>"
            cr_match = re.search(r'CR\s+([\d/]+)', title_text, re.IGNORECASE)
            if cr_match:
                creature.cr = cr_match.group(1)
        
        # Find the stat block paragraph (starts with XP)
        xp_p = None
        for p in article.find_all('p'):
            text = p.get_text(strip=True)
            if text.startswith('XP '):
                xp_p = p
                break
        
        if not xp_p:
            # No stat block found - might be a parent page with subpages
            return None
        
        # Parse the stat block sections
        self._parse_stat_block(xp_p, creature)
        
        # Parse special abilities (h3 headers after ecology section)
        self._parse_special_abilities(article, creature)
        
        # Validation: require at least CR, type, and one combat stat
        if not creature.cr or not creature.creature_type:
            return None
        
        return creature
    
    def _parse_stat_block(self, start_p: Tag, creature: BestiaryData):
        """Parse the stat block starting from XP paragraph"""
        
        current_section = "header"
        current_p = start_p
        
        while current_p:
            # Replace <br/> tags with a special marker, then get text
            # This preserves actual line breaks from <br/> without adding breaks at every tag
            p_copy = BeautifulSoup(str(current_p), 'lxml')
            for br in p_copy.find_all('br'):
                br.replace_with('|||LINEBREAK|||')
            text = p_copy.get_text(separator=' ', strip=True).replace('|||LINEBREAK|||', '\n')
            
            # Check if this is a section divider
            if current_p.get('class') and 'divider' in current_p.get('class'):
                section_text = text.upper()
                if 'DEFENSE' in section_text:
                    current_section = 'defense'
                elif 'OFFENSE' in section_text:
                    current_section = 'offense'
                elif 'STATISTICS' in section_text or 'TACTICS' in section_text:
                    current_section = 'statistics'
                elif 'ECOLOGY' in section_text:
                    current_section = 'ecology'
                elif 'SPECIAL' in section_text:
                    current_section = 'special'
                current_p = current_p.find_next('p')
                continue
            
            # Parse based on current section
            if current_section == "header":
                self._parse_header_section(text, creature)
            elif current_section == "defense":
                # Split into lines and parse each
                for line in text.split('\n'):
                    line = line.strip()
                    if line:
                        self._parse_defense_section(line, creature)
            elif current_section == "offense":
                # Split into lines and parse each
                for line in text.split('\n'):
                    line = line.strip()
                    if line:
                        self._parse_offense_section(line, current_p, creature)
            elif current_section == "statistics":
                # Split into lines and parse each
                for line in text.split('\n'):
                    line = line.strip()
                    if line:
                        self._parse_statistics_section(line, creature)
            elif current_section == "ecology":
                # Split into lines and parse each
                for line in text.split('\n'):
                    line = line.strip()
                    if line:
                        self._parse_ecology_section(line, creature)
            
            # Move to next paragraph
            next_p = current_p.find_next_sibling('p')
            
            # Stop if we hit a section divider that's not a stat block section
            # or if we hit another h1/h2/h3
            next_elem = current_p.find_next_sibling()
            if next_elem and next_elem.name in ['h1', 'h2', 'h3']:
                # Check if it's a variant or special abilities header
                header_text = next_elem.get_text(strip=True).lower()
                if 'variant' in header_text or 'special abilit' in header_text:
                    break
                # Otherwise continue if there's a paragraph after it
                next_p = next_elem.find_next('p')
            
            current_p = next_p
    
    def _parse_header_section(self, text: str, creature: BestiaryData):
        """Parse XP and type line"""
        
        lines = text.split('\n')
        
        for i, line in enumerate(lines):
            line = line.strip()
            if not line:
                continue
            
            # XP line
            if line.startswith('XP '):
                xp_match = re.match(r'XP\s+([\d,]+)', line)
                if xp_match:
                    creature.xp = xp_match.group(1)
            
            # Race line (e.g., "Duergar warrior 1")
            # Comes after XP but before alignment line
            elif not line.startswith('XP') and not line.startswith('Init') and not creature.race:
                # Check if this is the alignment line instead
                alignment_pattern = r'^(LG|LN|LE|NG|N|NE|CG|CN|CE)\s+'
                if not re.match(alignment_pattern, line):
                    # This is the race line
                    creature.race = line
            
            # Type line (alignment, size, type, subtype)
            # Combine this line with the next few to handle multi-line types
            alignment_pattern = r'^(LG|LN|LE|NG|N|NE|CG|CN|CE)\s+'
            if re.match(alignment_pattern, line):
                # Combine current and next few lines to get full type info
                full_line = ' '.join([l.strip() for l in lines[i:i+6] if l.strip()])
                
                creature.alignment = line.split()[0]
                
                # Size
                sizes = ['Fine', 'Diminutive', 'Tiny', 'Small', 'Medium', 'Large', 'Huge', 'Gargantuan', 'Colossal']
                for size in sizes:
                    if size in full_line:
                        creature.size = size
                        break
                
                # Type (after size) - match multi-word types like "magical beast"
                type_pattern = r'(aberration|animal|construct|dragon|fey|humanoid|magical\s+beast|monstrous\s+humanoid|ooze|outsider|plant|undead|vermin)'
                type_match = re.search(type_pattern, full_line, re.IGNORECASE)
                if type_match:
                    creature.creature_type = type_match.group(1)
                
                # Subtypes (in parentheses)
                subtype_match = re.search(r'\(([^)]+)\)', full_line)
                if subtype_match:
                    subtypes_str = subtype_match.group(1)
                    creature.subtypes = [s.strip() for s in subtypes_str.split(',')]
            
            # Init and Senses line
            if 'Init' in line:
                init_match = re.search(r'Init\s+([^;]+)', line)
                if init_match:
                    creature.init = init_match.group(1).strip()
                
                senses_match = re.search(r'Senses\s+([^;]+)', line)
                if senses_match:
                    creature.senses = senses_match.group(1).strip()
                
                perception_match = re.search(r'Perception\s+([^\n]+)', line)
                if perception_match:
                    creature.perception = perception_match.group(1).strip()
            
            # Aura
            if 'Aura' in line:
                aura_match = re.search(r'Aura\s+([^\n]+)', line)
                if aura_match:
                    creature.aura = aura_match.group(1).strip()
    
    def _parse_defense_section(self, text: str, creature: BestiaryData):
        """Parse defense stats"""
        
        if text.startswith('AC '):
            # AC line: "AC 17, touch 10, flat-footed 16 (+1 Dex, +7 natural, –1 size)"
            ac_match = re.match(r'AC\s+(\d+)', text)
            if ac_match:
                creature.ac = ac_match.group(1)
            
            # Extract details in parentheses
            details_match = re.search(r'\(([^)]+)\)', text)
            if details_match:
                creature.ac_details = details_match.group(1)
        
        elif text.startswith('hp '):
            # HP line: "hp 57 (6d10+24)"
            hp_match = re.match(r'hp\s+(\d+)', text)
            if hp_match:
                creature.hp = hp_match.group(1)
            
            details_match = re.search(r'\(([^)]+)\)', text)
            if details_match:
                creature.hp_details = details_match.group(1)
        
        elif text.startswith('Fort '):
            # Saves line: "Fort +9, Ref +6, Will +3"
            fort_match = re.search(r'Fort\s+([^,]+)', text)
            if fort_match:
                creature.fort = fort_match.group(1).strip()
            
            ref_match = re.search(r'Ref\s+([^,]+)', text)
            if ref_match:
                creature.ref = ref_match.group(1).strip()
            
            will_match = re.search(r'Will\s+([^\n;]+)', text)
            if will_match:
                creature.will = will_match.group(1).strip()
        
        elif 'Defensive Abilities' in text or 'Defensive' in text:
            da_match = re.search(r'Defensive Abilities\s+([^\n]+)', text, re.IGNORECASE)
            if da_match:
                creature.defensive_abilities = da_match.group(1).strip()
        
        elif text.startswith('DR '):
            creature.dr = text.replace('DR ', '', 1).strip()
        
        elif text.startswith('Immune '):
            creature.immune = text.replace('Immune ', '', 1).strip()
        
        elif text.startswith('Resist '):
            creature.resist = text.replace('Resist ', '', 1).strip()
        
        elif text.startswith('SR '):
            creature.sr = text.replace('SR ', '', 1).strip()
        
        elif 'Weaknesses' in text:
            weak_match = re.search(r'Weaknesses\s+([^\n]+)', text, re.IGNORECASE)
            if weak_match:
                creature.weaknesses = weak_match.group(1).strip()
    
    def _parse_offense_section(self, text: str, p_tag: Tag, creature: BestiaryData):
        """Parse offense stats"""
        
        if text.startswith('Speed '):
            creature.speed = text.replace('Speed ', '', 1).strip()
        
        elif text.startswith('Melee '):
            # Can have multiple melee attacks
            attacks = text.replace('Melee ', '', 1).strip()
            creature.melee.append(attacks)
        
        elif text.startswith('Ranged '):
            attacks = text.replace('Ranged ', '', 1).strip()
            creature.ranged.append(attacks)
        
        elif text.startswith('Space '):
            space_match = re.search(r'Space\s+([^;]+)', text)
            if space_match:
                creature.space = space_match.group(1).strip()
            
            reach_match = re.search(r'Reach\s+([^\n]+)', text)
            if reach_match:
                creature.reach = reach_match.group(1).strip()
        
        elif 'Special Attacks' in text:
            sa_match = re.search(r'Special Attacks\s+([^\n]+)', text, re.IGNORECASE)
            if sa_match:
                attacks_str = sa_match.group(1).strip()
                creature.special_attacks.append(attacks_str)
        
        elif 'Spell-Like Abilities' in text:
            # Capture entire spell-like abilities block (may span multiple <p> tags)
            creature.spell_like_abilities = self._extract_spell_block(p_tag)
        
        elif 'Spells Prepared' in text or 'Spells Known' in text:
            if 'Prepared' in text:
                creature.spells_prepared = self._extract_spell_block(p_tag)
            elif 'Known' in text:
                creature.spells_known = self._extract_spell_block(p_tag)
    
    def _extract_spell_block(self, start_p: Tag) -> str:
        """Extract spell block including indented sub-paragraphs"""
        lines = [start_p.get_text(separator='\n', strip=False)]
        
        # Look for following <p> tags with style="margin-left" (indented spell lines)
        next_p = start_p.find_next_sibling('p')
        while next_p:
            style = next_p.get('style', '')
            if 'margin-left' in style:
                lines.append(next_p.get_text(separator='\n', strip=False))
                next_p = next_p.find_next_sibling('p')
            else:
                break
        
        return '\n'.join(lines)
    
    def _parse_statistics_section(self, text: str, creature: BestiaryData):
        """Parse statistics"""
        
        # Ability scores line: "Str 20, Dex 13, Con 18, Int 9, Wis 13, Cha 10"
        if 'Str ' in text and 'Dex ' in text:
            str_match = re.search(r'Str\s+(\d+|—)', text)
            if str_match:
                creature.str_score = str_match.group(1)
            
            dex_match = re.search(r'Dex\s+(\d+|—)', text)
            if dex_match:
                creature.dex_score = dex_match.group(1)
            
            con_match = re.search(r'Con\s+(\d+|—)', text)
            if con_match:
                creature.con_score = con_match.group(1)
            
            int_match = re.search(r'Int\s+(\d+|—)', text)
            if int_match:
                creature.int_score = int_match.group(1)
            
            wis_match = re.search(r'Wis\s+(\d+|—)', text)
            if wis_match:
                creature.wis_score = wis_match.group(1)
            
            cha_match = re.search(r'Cha\s+(\d+|—)', text)
            if cha_match:
                creature.cha_score = cha_match.group(1)
        
        elif 'Base Atk' in text or 'Base Attack' in text:
            # "Base Atk +6; CMB +12; CMD 23 (27 vs. trip)"
            atk_match = re.search(r'Base\s+(?:Atk|Attack)\s+([^;]+)', text, re.IGNORECASE)
            if atk_match:
                creature.base_atk = atk_match.group(1).strip()
            
            cmb_match = re.search(r'CMB\s+([^;]+)', text)
            if cmb_match:
                creature.cmb = cmb_match.group(1).strip()
            
            cmd_match = re.search(r'CMD\s+([^\n]+)', text)
            if cmd_match:
                creature.cmd = cmd_match.group(1).strip()
        
        elif text.startswith('Feats '):
            feats_str = text.replace('Feats ', '', 1).strip()
            # Split by comma, but not inside parentheses
            feat_list = re.split(r',\s*(?![^()]*\))', feats_str)
            creature.feats = [f.strip() for f in feat_list if f.strip()]
        
        elif text.startswith('Skills '):
            # "Skills Perception +11, Stealth +4 (+10 in snow), Survival +5; Racial Modifiers +2 Perception..."
            skills_match = re.search(r'Skills\s+([^;]+)', text)
            if skills_match:
                skills_str = skills_match.group(1).strip()
                # Split by comma, but not inside parentheses
                skill_list = re.split(r',\s*(?![^()]*\))', skills_str)
                creature.skills = [s.strip() for s in skill_list if s.strip()]
            
            # Racial Modifiers
            rm_match = re.search(r'Racial Modifiers\s+([^\n]+)', text, re.IGNORECASE)
            if rm_match:
                creature.racial_modifiers = rm_match.group(1).strip()
        
        elif text.startswith('Languages '):
            creature.languages = text.replace('Languages ', '', 1).strip()
        
        elif text.startswith('SQ '):
            creature.sq = text.replace('SQ ', '', 1).strip()
    
    def _parse_ecology_section(self, text: str, creature: BestiaryData):
        """Parse ecology section"""
        
        if text.startswith('Environment '):
            creature.environment = text.replace('Environment ', '', 1).strip()
        
        elif text.startswith('Organization '):
            creature.organization = text.replace('Organization ', '', 1).strip()
        
        elif text.startswith('Treasure '):
            creature.treasure = text.replace('Treasure ', '', 1).strip()
    
    def _parse_special_abilities(self, article: Tag, creature: BestiaryData):
        """Parse special abilities section (h3/h4 headers after ecology)"""
        
        # Find any h3/h4 headers that might be special abilities
        # These typically come after the main stat block
        
        # Look for headers that indicate special abilities
        for header in article.find_all(['h3', 'h4']):
            header_text = header.get_text(strip=True)
            
            # Skip common non-ability headers
            if any(skip in header_text.lower() for skip in ['variant', 'character', 'subpage']):
                continue
            
            # Check if this is a special ability (has "Ex", "Su", "Sp" suffix)
            ability_match = re.search(r'^(.+?)\s*\((Ex|Su|Sp|SLA)\)\s*$', header_text, re.IGNORECASE)
            if ability_match:
                ability_name = ability_match.group(1).strip()
                ability_type = ability_match.group(2).upper()
                
                # Get description from following <p> tags
                description_parts = []
                next_elem = header.find_next_sibling()
                while next_elem and next_elem.name == 'p':
                    desc = next_elem.get_text(strip=True)
                    if desc:
                        description_parts.append(desc)
                    next_elem = next_elem.find_next_sibling()
                    
                    # Stop if we hit another header
                    if next_elem and next_elem.name in ['h1', 'h2', 'h3', 'h4']:
                        break
                
                full_desc = ' '.join(description_parts)
                creature.special_abilities[f"{ability_name} ({ability_type})"] = full_desc
    
    def _generate_filename(self, creature_name: str) -> str:
        """Generate a filesystem-safe filename from creature name"""
        # Remove special characters, replace spaces with hyphens
        safe_name = re.sub(r'[^\w\s-]', '', creature_name.lower())
        safe_name = re.sub(r'[\s_]+', '_', safe_name)
        safe_name = safe_name.strip('_')
        return safe_name
    
    def batch_process_bestiary(self, input_dir: Path, output_dir: Path, verbose: bool = True):
        """
        Process all bestiary HTML files in a directory tree.
        
        Args:
            input_dir: Root directory containing bestiary HTML files
            output_dir: Directory to write JSON output files
            verbose: Print progress messages
        """
        input_dir = Path(input_dir)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Find all index.html files recursively
        html_files = list(input_dir.rglob("index.html"))
        
        if verbose:
            print(f"Found {len(html_files)} HTML files to process")
            print("=" * 70)
        
        stats = {
            "total_files": len(html_files),
            "creatures_extracted": 0,
            "files_skipped": 0,
            "files_processed": 0,
            "errors": 0,
        }
        
        for i, html_path in enumerate(html_files, 1):
            if verbose:
                rel_path = html_path.relative_to(input_dir)
                print(f"[{i}/{len(html_files)}] Processing {rel_path}...", end=" ")
            
            try:
                creature_data = self.parse_file(html_path)
                
                if not creature_data:
                    if verbose:
                        print("⚠️  Skipped (no stat block)")
                    stats["files_skipped"] += 1
                    continue
                
                # Skip if no description (likely index page)
                if not creature_data.description:
                    if verbose:
                        print("⚠️  Skipped (no description)")
                    stats["files_skipped"] += 1
                    continue
                
                # Generate filename from creature name
                filename = self._generate_filename(creature_data.name) + ".json"
                output_path = output_dir / filename
                
                # Write JSON
                with open(output_path, "w", encoding="utf-8") as f:
                    json.dump(asdict(creature_data), f, indent=2, ensure_ascii=False)
                
                stats["creatures_extracted"] += 1
                stats["files_processed"] += 1
                
                if verbose:
                    print(f"✅ {creature_data.name} (CR {creature_data.cr})")
                
            except Exception as e:
                stats["errors"] += 1
                if verbose:
                    print(f"❌ Error: {e}")
        
        # Print summary
        if verbose:
            print("=" * 70)
            print(f"Batch processing complete!")
            print(f"  Total files scanned: {stats['total_files']}")
            print(f"  Creatures extracted: {stats['creatures_extracted']}")
            print(f"  Files skipped: {stats['files_skipped']}")
            print(f"  Errors: {stats['errors']}")
            print(f"  Output directory: {output_dir.absolute()}")


def main():
    """CLI entry point"""
    parser = argparse.ArgumentParser(
        description="Parse d20pfsrd.com bestiary HTML into structured JSON"
    )
    parser.add_argument(
        "input",
        type=Path,
        help="HTML file or directory to parse"
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Process all HTML files in directory tree"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("bestiary"),
        help="Output directory for JSON files (batch mode)"
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress progress output"
    )
    
    args = parser.parse_args()
    
    parser_instance = BestiaryParser()
    
    if args.batch:
        # Batch mode
        parser_instance.batch_process_bestiary(
            args.input,
            args.output_dir,
            verbose=not args.quiet
        )
    else:
        # Single file mode
        creature_data = parser_instance.parse_file(args.input)
        
        if creature_data:
            # Print JSON to stdout
            print(json.dumps(asdict(creature_data), indent=2, ensure_ascii=False))
        else:
            print("Failed to parse creature data", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    import sys
    main()

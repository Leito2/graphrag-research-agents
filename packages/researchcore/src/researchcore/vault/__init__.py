"""The vault as a source: Obsidian parsing, link resolution, chunking and the indexing policy (PLAN §3)."""
from researchcore.vault.chunker import Chunk, Section, chunk_note
from researchcore.vault.parser import Link, ParsedNote, parse_note
from researchcore.vault.policy import IndexPolicy
from researchcore.vault.resolver import LinkResolver, ancestor_folders, note_key

__all__ = ["Chunk", "IndexPolicy", "Link", "LinkResolver", "ParsedNote", "Section", "ancestor_folders",
           "chunk_note", "note_key", "parse_note"]

"""Pure parse → graph step (design §3): no I/O, so the same note always produces the same NoteGraph."""
from pathlib import PurePosixPath

from researchcore.indexing.model import NoteGraph, ResolvedLink
from researchcore.vault.chunker import chunk_note
from researchcore.vault.parser import ParsedNote
from researchcore.vault.resolver import LinkResolver


def resolve_links(parsed: ParsedNote, resolver: LinkResolver) -> tuple[ResolvedLink, ...]:
    links: dict[ResolvedLink, None] = {}              # a dict keeps order and drops identical links
    for link in parsed.links:
        kind, path = resolver.classify(link.target, parsed.path)
        key, name = resolver.link_key(link.target, parsed.path)
        # Excluded and private notes are not gaps (REQ-17). The link is kept without their path, so it can
        # be found again when the note stops being excluded.
        target = (key or name) if path is None or kind == "excluded" else path
        links[ResolvedLink(kind=kind, target=target, target_key=key, target_name=name, alias=link.alias,
                           heading=link.heading, embed=link.embed)] = None
    return tuple(links)


def build_note_graph(parsed: ParsedNote, text: str, resolver: LinkResolver, hash: str,  # noqa: A002
                     mtime: float) -> NoteGraph:
    folders = tuple(str(p) for p in reversed(PurePosixPath(parsed.path).parents) if str(p) != ".")
    return NoteGraph(path=parsed.path, title=parsed.title, hash=hash, mtime=mtime,
                     frontmatter_error=parsed.frontmatter_error, folders=folders,
                     tags=tuple(sorted(parsed.tags)), sections=tuple(chunk_note(parsed, text)),
                     links=resolve_links(parsed, resolver))

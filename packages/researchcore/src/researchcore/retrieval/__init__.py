"""Retrieval modes. Each turns a question into a list of Evidence; nothing else may differ (REQ-34)."""

from researchcore.retrieval.global_ import GlobalRetriever, StaleCommunities
from researchcore.retrieval.local import LocalRetriever
from researchcore.retrieval.vector import DEFAULT_K, VectorRetriever, as_evidence

__all__ = [
    "DEFAULT_K",
    "GlobalRetriever",
    "LocalRetriever",
    "StaleCommunities",
    "VectorRetriever",
    "as_evidence",
]

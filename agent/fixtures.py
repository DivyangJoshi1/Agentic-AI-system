"""SYNTHETIC offline data: a fictional note-taking market. Nothing here describes a real company.

Used only by `--tools simulated` (offline demo / tests). The simulated tools implement the same
interface and the same result validation as the live ones, so the agent code path is identical.
"""
from __future__ import annotations

import re

from .tools import FetchPage, Tool, ToolError, WebSearch

PAGES = [
    {
        "url": "https://nimbusnote.example/about",
        "title": "NimbusNote - About the company",
        "keywords": "nimbusnote company overview about pricing",
        "snippet": "NimbusNote is a cloud note-taking platform founded in 2019, serving 4.2 million registered users.",
        "text": ("NimbusNote is a cloud note-taking and knowledge management platform founded in 2019 in Lisbon. "
                 "As of 2025 it reports 4.2 million registered users and $38 million in annual recurring revenue. "
                 "NimbusNote Pro costs $8 per user per month and the Team plan costs $15 per user per month. "
                 "Positioning: simple, fast notes with strong team sharing."),
    },
    {
        "url": "https://reviews.example/best-nimbusnote-alternatives-2025",
        "title": "Best NimbusNote alternatives compared (2025) - Review Roundup",
        "keywords": "nimbusnote competitors alternatives compared best notes",
        "snippet": "We compare the leading note-taking apps and the best NimbusNote alternatives for teams and individuals.",
        "text": ("Reviewers rank PaperTrail, NimbusNote, MindMesh and Quillbase as the four leading note-taking platforms in 2025. "
                 "PaperTrail wins on integrations, MindMesh on AI features, and Quillbase on privacy and self-hosting. "
                 "NimbusNote is praised for its onboarding speed but criticised for limited offline editing."),
    },
    {
        "url": "https://papertrail.example/company",
        "title": "PaperTrail - Company facts",
        "keywords": "nimbusnote competitors alternatives papertrail notes",
        "snippet": "PaperTrail is a note-taking suite with 6.1 million registered users and a large integration marketplace.",
        "text": ("PaperTrail is an established note-taking suite founded in 2016 in Berlin. "
                 "It reports 6.1 million registered users and $55 million in annual recurring revenue as of 2025. "
                 "PaperTrail Pro costs $10 per user per month. "
                 "Positioning: the broadest integration marketplace in the category."),
    },
    {
        "url": "https://quillbase.example/about",
        "title": "Quillbase - About us",
        "keywords": "nimbusnote competitors alternatives quillbase notes opensource",
        "snippet": "Quillbase is an open-source, self-hostable notes app with 1.8 million registered users.",
        "text": ("Quillbase is an open-source notes application founded in 2021 in Toronto. "
                 "It reports 1.8 million registered users and $12 million in annual recurring revenue as of 2025. "
                 "Quillbase Pro costs $6 per user per month, and self-hosting is free. "
                 "Positioning: privacy-first, open-source and self-hostable."),
    },
    {
        "url": "https://mindmesh.example/press",
        "title": "MindMesh - Press kit",
        "keywords": "nimbusnote competitors alternatives mindmesh notes ai",
        "snippet": "MindMesh is an AI-first, graph-based notes tool with 2.9 million registered users.",
        "text": ("MindMesh is a graph-based, AI-first notes tool founded in 2020 in Austin. "
                 "It reports 2.9 million registered users and $21 million in annual recurring revenue as of 2025. "
                 "MindMesh Pro costs $12 per user per month. "
                 "Positioning: AI-assisted linking and summarisation of notes."),
    },
    {
        "url": "https://history.example/notebooks",
        "title": "A short history of the paper notebook",
        "keywords": "history paper notebook stationery",
        "snippet": "From codices to Moleskines: how the paper notebook evolved.",
        "text": "Paper notebooks have been used for centuries. " * 10,
    },
]
BY_URL = {p["url"]: p for p in PAGES}
_TOK = re.compile(r"[a-z0-9]+")


class SimulatedSearch(WebSearch):
    def run(self, query: str, max_results: int = 5) -> dict:
        q = set(_TOK.findall(query.lower()))
        scored = []
        for i, p in enumerate(PAGES):
            hay = set(_TOK.findall((p["keywords"] + " " + p["title"]).lower()))
            score = len(q & hay)
            if score:
                scored.append((-score, i, p))
        scored.sort(key=lambda t: (t[0], t[1]))
        results = [{"title": p["title"], "url": p["url"], "snippet": p["snippet"]} for _, _, p in scored[:max_results]]
        return {"query": query, "results": results}


class SimulatedFetch(FetchPage):
    def run(self, url: str) -> dict:
        page = BY_URL.get(url)
        if page is None:
            raise ToolError("HTTP 404", "not_found")
        return {"url": url, "title": page["title"], "text": page["text"]}

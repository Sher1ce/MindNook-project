"""Diversify v4 topic candidates before applying the outline token budget."""

import re
import unicodedata

from ...schemas.course_spec import MAX_COURSE_LESSONS, MIN_COURSE_LESSONS

LIGHTWEIGHT_LESSONS = 8
GLOBAL_TOPIC_LIMIT = 36
_BROAD_GOAL = re.compile(r"系统|全面|从零到|全章|完整覆盖|吃透|comprehensive|in.depth|end.to.end", re.I)
_FOCUSED_GOAL = re.compile(r"只学|仅学|只(?:需|要)|聚焦|专项|具体项目|single topic|focus(?:ed)? on|only", re.I)


def outline_label_key(text):
    return re.sub(r"[^\w+#]|_", "", unicodedata.normalize("NFKC", text).casefold())


def resolve_adaptive_spec(spec, topic_count, goal):
    if spec.pace != "adaptive" or not topic_count:
        return spec
    scope = " ".join((goal, spec.goal_type, spec.focus_constraints.notes, *spec.focus_constraints.tags))
    if _FOCUSED_GOAL.search(scope):
        target = LIGHTWEIGHT_LESSONS
    elif _BROAD_GOAL.search(scope):
        target = MAX_COURSE_LESSONS
    else:
        target = 12
    return spec.model_copy(update={"target_lessons": max(MIN_COURSE_LESSONS, min(target, topic_count))})


def balanced_topics(topics, relevance, *, limit=12):
    # First pass gives each document a turn before taking a second topic.
    counts = {}
    ranked_topics = []
    for topic in sorted(topics, key=lambda t: len(t.terms & relevance), reverse=True):
        doc = topic.excerpts[0].hit.chunk.document_id
        ranked_topics.append((counts.get(doc, 0), topic))
        counts[doc] = counts.get(doc, 0) + 1
    topics = [topic for _, topic in sorted(ranked_topics, key=lambda pair: pair[0])[:limit]]
    represented = {t.excerpts[0].hit.chunk.document_id for t in topics}
    for t in topics:
        # A merged topic may be the only surviving anchor for a later document.
        extra = next((e for e in t.excerpts if e.hit.chunk.document_id not in represented
                      and e.role == "concept"), None)
        if extra:
            t.excerpts.remove(extra)
            t.excerpts.insert(1, extra)
            represented.add(extra.hit.chunk.document_id)
    return topics


def planning_view(source):
    return {key: source[key] for key in ("topic_id", "document_number", "heading", "text")
            if key in source}

"""Slot tagging (layer 4): which words fill which slot."""

from .tagger import SlotExample, SlotTagger, TaggedSpan, build_doc, load_language, span_f1

__all__ = ["SlotExample", "SlotTagger", "TaggedSpan", "build_doc", "load_language", "span_f1"]

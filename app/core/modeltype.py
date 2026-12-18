"""What does a model do? Badges and filter buckets from Hub metadata.

Evidence, strongest first: the official pipeline_tag, then the repo's tags,
then its files (an mmproj file is a vision projector for llama.cpp).
Nothing matched -> "unlabeled". We never guess.

Decision models (a probability per allowed option, no chat) have no Hub pipeline tag.
They carry the community tag "decision-model", or a decision word in the repo name plus a
decision-flavoured tag. Neither tag family alone is enough: chat models carry them too.
"""
from __future__ import annotations

import re

# Hub pipeline tags and free-form tags -> type id. Tags often repeat pipeline names,
# so one table serves both.
_TAG_TYPE = {
    # text
    "text-generation": "text", "text2text-generation": "text", "conversational": "text",
    "translation": "text", "summarization": "text", "question-answering": "text",
    # vision (image in, text out)
    "image-text-to-text": "vision", "image-to-text": "vision", "visual-question-answering": "vision",
    "video-text-to-text": "vision", "document-question-answering": "vision",
    "vision": "vision", "vlm": "vision", "multimodal": "vision",
    # everything in, everything out
    "any-to-any": "omni",
    # audio
    "automatic-speech-recognition": "stt", "audio-text-to-text": "stt", "audio-classification": "stt",
    "speech-recognition": "stt", "asr": "stt",
    "text-to-speech": "tts", "tts": "tts",
    # On the Hub, text-to-audio is mostly music and sound effects, rarely speech.
    "text-to-audio": "audio_gen", "audio-generation": "audio_gen", "sound-effects": "audio_gen",
    "music-generation": "music", "text-to-music": "music", "music": "music",
    "audio-to-audio": "audio", "audio": "audio", "speech": "audio",
    # generation
    "text-to-image": "image_gen", "image-to-image": "image_gen",
    "text-to-video": "video_gen", "image-to-video": "video_gen", "image-text-to-video": "video_gen",
    "video-generation": "video_gen", "i2v": "video_gen", "t2v": "video_gen",
    # retrieval
    "feature-extraction": "embeddings", "sentence-similarity": "embeddings",
    "embedding": "embeddings", "embeddings": "embeddings",
}

# Decision models: the strong tag, and the weaker tags that only count with a decision name.
DECISION_TAG = "decision-model"
DECISION_HINTS = frozenset({
    "typed-decisions", "typed-decision", "decision-index", "structured-decisions",
    "calibrated-probabilities", "calibrated-decisions", "decision-engine", "decision-api",
    "jevbench", "decision", "system-one", "systemone",
})
# "Decision", "Decide", "Decider" in a name; not "Undecided" or "Indecision".
_DECISION_NAME = re.compile(r"(?<!un)(?<!in)deci(?:sion|de)", re.IGNORECASE)
# What a decision model keeps besides its Decision badge: image input still needs the mmproj.
_DECISION_KEEPS = {"vision", "vision_no_proj"}

# Display order of badges.
_ORDER = ["decision", "text", "vision", "vision_no_proj", "omni", "stt", "tts", "music", "audio_gen", "audio",
          "image_gen", "video_gen", "embeddings"]

_BUCKETS = {
    "text": {"text", "vision", "vision_no_proj", "omni"},
    "vision": {"vision", "vision_no_proj", "omni"},
    "audio": {"stt", "tts", "music", "audio_gen", "audio"},
    "image": {"image_gen"},
    "video": {"video_gen"},
    "embeddings": {"embeddings"},
    "decision": {"decision"},
}
BUCKETS = list(_BUCKETS)

# Hub pipeline tags queried directly when a filter is on (the Hub-side half of the search).
BUCKET_PIPELINES = {
    "text": ["text-generation", "image-text-to-text"],
    "vision": ["image-text-to-text", "any-to-any"],
    "audio": ["automatic-speech-recognition", "text-to-speech", "text-to-audio", "audio-text-to-text"],
    "image": ["text-to-image", "image-to-image"],
    "video": ["text-to-video", "image-to-video", "image-text-to-video"],
    "embeddings": ["feature-extraction", "sentence-similarity"],
}
# Hub tags queried directly when a filter is on (for types with no pipeline tag of their own).
BUCKET_TAGS = {
    "decision": [DECISION_TAG],
}

_AUDIO = {"stt", "tts", "music", "audio_gen", "audio"}
_GENERATORS = {"image_gen", "video_gen", "music", "tts", "audio_gen"}
_WEAK_VISION = {"vision", "vlm", "multimodal"}

# When Hugging Face gives an official type, tags may only add types from the same family.
# (A text model's stray "feature-extraction" tag doesn't make it an embedding model.)
_CHAT = {"text", "vision", "omni", "stt", "tts", "audio"}
_SOUND = {"stt", "tts", "music", "audio_gen", "audio", "text"}
_FAMILY = {
    "text": _CHAT, "vision": _CHAT, "omni": _CHAT,
    "stt": _SOUND, "tts": _SOUND, "music": _SOUND, "audio_gen": _SOUND, "audio": _SOUND,
    "image_gen": {"image_gen"}, "video_gen": {"video_gen"}, "embeddings": {"embeddings"},
}
# Shown only when nothing more specific is there.
_GENERIC = {"audio": _AUDIO - {"audio"}, "audio_gen": {"music", "tts"}}


def is_decision(tags: list[str] | None, name: str | None = None) -> bool:
    """The decision-model tag, or a decision word in the repo's own name plus a decision-flavoured tag."""
    low = {(t or "").lower() for t in tags or []}
    if DECISION_TAG in low:
        return True
    own_name = (name or "").rsplit("/", 1)[-1]
    return bool(low & DECISION_HINTS) and bool(_DECISION_NAME.search(own_name))


def classify(pipeline_tag: str | None, tags: list[str] | None, files: list[str] | None,
             name: str | None = None) -> dict:
    """files=None means "not known" (no mmproj judgement); [] means the repo is empty.
    name is the repo id ("owner/name"); only the part after the slash counts as evidence."""
    official = _TAG_TYPE.get((pipeline_tag or "").lower())
    found: set[str] = {official} if official else set()
    weak_vision = False
    for t in tags or []:
        low = (t or "").lower()
        if low in _WEAK_VISION:
            weak_vision = True
            continue
        kind = _TAG_TYPE.get(low)
        if kind:
            found.add(kind)
    if weak_vision:
        found.add("vision")
    if official:
        found &= _FAMILY[official]
    # "vision"/"multimodal" tags also decorate image, video and music generators;
    # they only mean image *input* when nothing says the model generates media.
    if weak_vision and found & _GENERATORS and official not in ("vision", "omni"):
        found.discard("vision")

    names = [f.rsplit("/", 1)[-1].lower() for f in files] if files is not None else None
    has_proj = bool(names) and any("mmproj" in n for n in names)
    has_gguf = bool(names) and any(n.endswith(".gguf") for n in names)
    labeled_vision = "vision" in found

    # An mmproj is a vision projector unless everything else says the model is about audio
    # or generates media (image generators ship mmproj text encoders, audio models audio encoders).
    vision_projector = has_proj and (labeled_vision or not (found & (_AUDIO | _GENERATORS)))
    if vision_projector:
        found.add("vision")
        if not (found - {"vision"}):
            found.add("text")   # an untagged GGUF with a vision projector is a chat VLM
    elif labeled_vision and has_gguf:
        # Labeled vision, but no projector shipped: image input won't work from the GGUF alone.
        found.discard("vision")
        found.add("vision_no_proj")

    for generic, specific in _GENERIC.items():
        if found & specific:
            found.discard(generic)   # "Audio" adds nothing next to Speech-to-text / TTS / Music
    # An official generator label (text-to-image, text-to-video...) outranks a community tag.
    decision = is_decision(tags, name) and official not in _GENERATORS
    if decision:
        # Text, Speech-to-text, Omni... describe what a model produces; this one produces probabilities.
        found = (found & _DECISION_KEEPS) | {"decision"}
    types = [t for t in _ORDER if t in found] or ["unlabeled"]
    buckets = [b for b, members in _BUCKETS.items() if found & members and not (decision and b == "text")]
    return {"types": types, "buckets": buckets, "vision_projector": vision_projector}

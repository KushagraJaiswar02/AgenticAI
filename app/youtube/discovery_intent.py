"""Local intent split for learning-resource requests; never opens media."""
import re

_ACTION = re.compile(r'^(?:(?:hey|hi|hello)[,!]?\s+)?(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:show|suggest|find|recommend|list)\b', re.I)
_RESOURCE = re.compile(r'\b(?:videos?|resources?|tutorials?|courses?|channels?|playlists?)\b', re.I)
_TOPIC = re.compile(r'\b(?:dedicated to|to learn(?: about)?|to study|about|for|on)\s+(.+?)\s*[?.!]*$', re.I)


def discovery_query(prompt, previous_topic=None):
    text = ' '.join(prompt.split())
    sentences = [part.strip() for part in re.split(r'[.!?]+\s*', text) if part.strip()]
    requests = [index for index, sentence in enumerate(sentences) if _ACTION.match(sentence) and _RESOURCE.search(sentence)]
    if not requests:
        return None
    index = requests[-1]
    match = _TOPIC.search(sentences[index])
    if not match:
        match = next((candidate for sentence in reversed(sentences[:index]) if (candidate := _TOPIC.search(sentence))), None)
    if not match:
        return ''
    topic = match.group(1).strip(' ?.!,')
    if topic.casefold() in {'it', 'this', 'that', 'this topic', 'that topic', 'me'}:
        return previous_topic or ''
    return topic[:300]


def topic_from_prompt(prompt):
    match = re.match(r'^(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:(?:tell me|teach me|explain)\s+(?:about\s+)?|what (?:is|are)\s+|i (?:want|would like) to (?:learn|study)(?: about)?\s+)(.+?)\s*[?.!]*$', prompt.strip(), re.I)
    if not match:
        return None
    topic = match.group(1).strip(' ?.!,')
    return topic[:300] if topic.casefold() not in {'it', 'this', 'that', 'more'} else None

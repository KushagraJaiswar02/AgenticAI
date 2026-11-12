import pytest
from app.youtube.discovery_intent import discovery_query, topic_from_prompt


@pytest.mark.parametrize('prompt', [
    'show me some videos to learn about transformers', 'suggest tutorials for transformers',
    'find courses about transformers', 'recommend channels on transformers', 'list playlists for transformers',
])
def test_discover_intent(prompt):
    assert discovery_query(prompt) == 'transformers'


def test_pronoun_and_existing_routes():
    from app.youtube_tools import parse_youtube_request
    assert topic_from_prompt('tell me about transformers') == 'transformers'
    assert discovery_query('show me some videos for it', 'transformers') == 'transformers'
    assert discovery_query('show me some videos for it') == ''
    assert discovery_query('play transformers explained') is None
    assert discovery_query('search YouTube for React tutorials') is None
    assert parse_youtube_request('search YouTube for React tutorials').query == 'React tutorials'

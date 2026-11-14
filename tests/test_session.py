import pytest
from voice_client.session import AudioSession, StableText


def test_finish_drains_but_rejects_new_audio():
    session = AudioSession()
    assert session.push(b'\0\0')
    session.finish()
    assert not session.push(b'\0\0')
    assert session.queue.get_nowait() == b'\0\0'


def test_bad_pcm_and_overflow():
    session = AudioSession(max_chunks=1)
    with pytest.raises(ValueError):
        session.push(b'1')
    session.push(b'12')
    with pytest.raises(RuntimeError):
        session.push(b'34')
    assert session.cancelled


def test_stable_prefix_and_late_revision():
    state = StableText()
    assert state.update('今天', now=0) == ('', False)
    assert state.update('今天下午', now=.3) == ('今天', False)
    assert state.update('今天下午开会', True) == ('下午开会', False)
    assert state.update('明天开会', True) == ('', True)


def test_cumulative_chinese_phrase_emits_exactly_once():
    phrase = '个人项目通用工作流'
    state = StableText()
    output = []
    for length in range(1, len(phrase) + 1):
        delta, conflict = state.update(phrase[:length])
        assert not conflict
        output.append(delta)
    delta, conflict = state.update(phrase, True)
    assert not conflict
    assert ''.join(output) + delta == phrase


def test_identical_partial_and_final_events_do_not_duplicate():
    state = StableText()
    phrase = '个人项目通用工作流'
    output = []
    for final in [False, False, False, True, True, True]:
        delta, conflict = state.update(phrase, final)
        assert not conflict
        output.append(delta)
    assert ''.join(output) == phrase


@pytest.mark.parametrize('phrase', ['看看', '人人', '我看看人人都可以使用'])
def test_legitimate_repetitions_are_preserved(phrase):
    state = StableText()
    output = []
    for length in range(1, len(phrase) + 1):
        delta, conflict = state.update(phrase[:length])
        assert not conflict
        output.append(delta)
    tail, conflict = state.update(phrase, True)
    assert not conflict
    assert ''.join(output) + tail == phrase
    assert state.update(phrase, True) == ('', False)


def test_fast_repeated_events_do_not_commit_before_hold():
    state = StableText(clock=lambda: 0)
    assert state.update('ab') == ('', False)
    assert state.update('ab', now=.1) == ('', False)
    assert state.update('ab', now=.299) == ('', False)
    assert state.update('ab', now=.3) == ('ab', False)


def test_prefix_ages_survive_gradual_extensions():
    state = StableText()
    assert state.update('a', now=0) == ('', False)
    assert state.update('ab', now=.1) == ('', False)
    assert state.update('abc', now=.2) == ('', False)
    assert state.update('abcd', now=.3) == ('a', False)
    assert state.update('abcd', now=.4) == ('b', False)
    assert state.update('abcd', now=.5) == ('c', False)
    assert state.update('abcd', now=.6) == ('d', False)


def test_revision_before_commit_restarts_only_changed_suffix():
    state = StableText()
    assert state.update('abcd', now=0) == ('', False)
    assert state.update('abcde', now=.1) == ('', False)
    assert state.update('abcXY', now=.2) == ('', False)
    assert state.update('abcXY', now=.3) == ('abc', False)
    assert state.update('abcXY', now=.5) == ('XY', False)
    assert state.update('abcde', now=.6) == ('', True)


def test_shortened_provisional_stalls_but_final_conflicts():
    state = StableText()
    assert state.update('abcd', True, now=0) == ('abcd', False)
    assert state.update('ab', now=.1) == ('', False)
    assert state.committed == 'abcd'
    assert state.update('a', now=.2) == ('', False)
    assert state.update('abcdef', True, now=.3) == ('ef', False)
    assert state.update('ab', True, now=.4) == ('', True)


def test_shortened_differing_prefix_conflicts():
    state = StableText()
    state.update('abcd', True, now=0)
    assert state.update('X', now=.1) == ('', True)


def test_unicode_and_final_bypass_preserve_all_characters():
    phrase = '\u4eba\u4eba\u770b\u770b\U0001f600\U00020000e\u0301\u3002'
    state = StableText()
    assert state.update(phrase, now=0) == ('', False)
    assert state.update(phrase, True, now=.001) == (phrase, False)
    assert state.update(phrase, True, now=.002) == ('', False)


def test_two_observations_required_even_after_long_wait():
    state = StableText(clock=lambda: 100)
    assert state.update('ab') == ('', False)
    assert state.update('ab', now=101) == ('ab', False)

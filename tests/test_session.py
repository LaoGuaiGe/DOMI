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
    assert state.update('今天') == ('', False)
    assert state.update('今天下午') == ('今天', False)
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

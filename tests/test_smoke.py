"""Smoke tests that do not require network access."""
from colabclient.config import config_dir, candidate_proxies
from colabclient.tunnel import strip_xssi
from colabclient.runtime import _pystr, _normalize_remote, format_reply
from colabclient import __version__


def test_version():
    assert __version__ == "1.0.0"


def test_strip_xssi():
    assert strip_xssi(")]}'\n{\"a\": 1}") == '{"a": 1}'
    assert strip_xssi('{"a": 1}') == '{"a": 1}'


def test_pystr():
    assert _pystr("/content/x'y.txt") == '"/content/x\'y.txt"'


def test_normalize_remote():
    result = _normalize_remote("D:/git/root/content/data.csv")
    assert result == "/content/data.csv"


def test_format_reply():
    reply = {
        "status": "ok",
        "outputs": [
            {"output_type": "stream", "text": "hello\n"},
            {"output_type": "execute_result", "data": {"text/plain": "42"}},
        ],
    }
    assert format_reply(reply) == "hello\n42"


def test_config_dir():
    assert config_dir().name == "colabclient"


def test_candidate_proxies_is_list():
    assert isinstance(candidate_proxies(), list)

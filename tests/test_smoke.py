"""Smoke tests that do not require network access."""
from colabclient.config import config_dir, candidate_proxies
from colabclient.tunnel import strip_xssi
from colabclient.runtime import _pystr, _normalize_remote, format_reply
from colabclient.history import HistoryStore, human_duration
from colabclient import __version__, Config


def test_version():
    assert __version__ == "1.1.0"


def test_strip_xssi():
    assert strip_xssi(")]}'\n{\"a\": 1}") == '{"a": 1}'
    assert strip_xssi('{"a": 1}') == '{"a": 1}'


def test_pystr():
    assert _pystr("/content/x'y.txt") == '"/content/x\'y.txt"'


def test_normalize_remote():
    assert _normalize_remote("D:/git/root/content/data.csv") == "/content/data.csv"
    assert _normalize_remote("D:/git/root/content") == "/content"


def test_human_duration():
    assert human_duration(45) == "45s"
    assert human_duration(125) == "2m 5s"
    assert human_duration(3700) == "1h 1m"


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
    assert config_dir().name == "colab-client"


def test_candidate_proxies_is_list():
    assert isinstance(candidate_proxies(), list)


def test_history_stats(tmp_path):
    store = HistoryStore(Config(tmp_path), "test")
    store.session_started("ep-1", "T4")
    store.command("print(1)", duration=0.5, status="ok", outputs=[])
    s = store.stats()
    assert s["command_count"] == 1
    assert s["last_command"] == "print(1)"
    assert s["total_execution_seconds"] == 0.5
    assert s["last_command_at"] is not None


def test_history_export(tmp_path):
    store = HistoryStore(Config(tmp_path), "test")
    store.command("print('x')", duration=0.1, status="ok",
                  outputs=[{"output_type": "stream", "text": "x\n"}])
    assert "print('x')" in store.export("md")
    assert "print('x')" in store.export("txt")
    nb = store.export("ipynb")
    assert '"nbformat": 4' in nb
    assert '"cells"' in nb

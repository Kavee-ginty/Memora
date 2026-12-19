import subprocess
from unittest.mock import Mock

import pytest

from memora.api.errors import ApiError
from memora.modules.ingestion.screen import inspect, scan, screen


def test_scanner_requires_clean_result():
    stream = Mock()
    stream.recv.side_effect = [b"stream: ", b"OK\0", b"stream: Synthetic FOUND\0", b""]
    assert scan(stream, b"fixture")
    assert stream.sendall.call_args_list[0].args[0][-1] == 0
    assert not scan(stream, b"fixture")
    with pytest.raises(OSError):
        scan(stream, b"fixture")


@pytest.mark.parametrize("media", ["image/png", "image/jpeg", "application/pdf"])
def test_malformed_content_fails(media):
    with pytest.raises(ValueError):
        inspect(b"synthetic", media)


@pytest.mark.parametrize("failure", [OSError(), subprocess.TimeoutExpired("screen", 15)])
def test_unavailable_or_timed_out_scanner_blocks_processing(monkeypatch, failure):
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=failure))
    with pytest.raises(ApiError) as caught:
        screen(b"fixture", "image/png")
    assert caught.value.status_code == 503 and caught.value.retryable

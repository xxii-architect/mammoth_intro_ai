import logging

import pytest
from uvicorn.logging import AccessFormatter

import api_server  # noqa: F401


@pytest.mark.parametrize("logger_name", ["uvicorn.access", "uvicorn.error"])
def test_uvicorn_redacts_tokens_in_message_and_arguments(logger_name):
    logger = logging.getLogger(logger_name)
    record = logger.makeRecord(
        logger_name,
        logging.INFO,
        __file__,
        1,
        '"WebSocket /ws/terminal?access_token=abc123" [accepted] %s',
        ("/path?other=1&access_token=secret&next=ok",),
        None,
    )

    assert logger.filter(record)
    assert record.getMessage() == (
        '"WebSocket /ws/terminal?access_token=[REDACTED]" [accepted] '
        "/path?other=1&access_token=[REDACTED]&next=ok"
    )


def test_uvicorn_error_redacts_websocket_path_argument():
    logger = logging.getLogger("uvicorn.error")
    record = logger.makeRecord(
        logger.name,
        logging.INFO,
        __file__,
        1,
        '%s - "WebSocket %s" [accepted]',
        ("127.0.0.1:1234", "/ws/terminal?access_token=abc123"),
        None,
    )

    assert logger.filter(record)
    assert record.getMessage() == (
        '127.0.0.1:1234 - "WebSocket /ws/terminal?access_token=[REDACTED]" [accepted]'
    )


def test_uvicorn_access_formatter_receives_redacted_path():
    logger = logging.getLogger("uvicorn.access")
    record = logger.makeRecord(
        logger.name,
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", "/?access_token=abc123&next=ok", "1.1", 200),
        None,
    )

    assert logger.filter(record)
    formatter = AccessFormatter("%(request_line)s %(status_code)s", use_colors=False)
    assert formatter.format(record) == (
        "GET /?access_token=[REDACTED]&next=ok HTTP/1.1 200 OK"
    )


def test_uvicorn_preserves_mapping_and_non_string_arguments():
    logger = logging.getLogger("uvicorn.error")
    record = logger.makeRecord(
        logger.name,
        logging.INFO,
        __file__,
        1,
        "%(path)s %(status)d",
        ({"path": "/?access_token=abc123#fragment", "status": 101},),
        None,
    )

    assert logger.filter(record)
    assert record.getMessage() == "/?access_token=[REDACTED]#fragment 101"

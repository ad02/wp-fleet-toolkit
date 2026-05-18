import logging
from core.logger import get_logger


def test_get_logger_returns_named_logger():
    log = get_logger("test.module")
    assert log.name == "nkp.test.module"
    assert isinstance(log, logging.Logger)


def test_get_logger_has_handler():
    log = get_logger("test.handler")
    assert len(log.handlers) >= 1 or len(logging.getLogger("fleet").handlers) >= 1


def test_agent_trace_logger():
    log = get_logger("agent.devops", agent_run_id="run-123")
    assert log.name == "nkp.agent.devops"

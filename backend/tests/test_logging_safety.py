import logging

from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app.agents.infrastructure.models import AgentMcp
from app.logging_safety import MASK, PINNED_LOGGERS, install_logging_safety

SECRET = "AIW-LOG-SAFETY-SECRET"


def test_pinned_loggers_do_not_emit_info_or_debug_at_root_debug(caplog) -> None:
    install_logging_safety()
    caplog.set_level(logging.DEBUG)
    for name in PINNED_LOGGERS:
        logger = logging.getLogger(name)
        logger.debug("debug %s", SECRET)
        logger.info("info %s", SECRET)
        logger.warning("warning-visible")
    for name in PINNED_LOGGERS:
        records = [record for record in caplog.records if record.name == name]
        assert [record.levelno for record in records] == [logging.WARNING]
        assert all(SECRET not in record.getMessage() for record in records)


def test_warning_records_mask_url_query_and_bearer(caplog) -> None:
    install_logging_safety()
    caplog.set_level(logging.DEBUG)
    logger = logging.getLogger("arbitrary.test")
    logger.warning(
        "打开 http://example.test/path?token=%s&other=yyy 与 Bearer %s",
        SECRET,
        SECRET,
    )
    text = caplog.records[-1].getMessage()
    assert SECRET not in text
    assert f"token={MASK}" in text
    assert f"other={MASK}" in text
    assert f"Bearer {MASK}" in text


def test_warning_records_mask_uppercase_scheme_and_lowercase_bearer(caplog) -> None:
    install_logging_safety()
    caplog.set_level(logging.DEBUG)
    logger = logging.getLogger("arbitrary.test")
    logger.warning("HTTPS://EXAMPLE.TEST/?TOKEN=abc bearer def")
    text = caplog.records[-1].getMessage()
    assert "abc" not in text
    assert "def" not in text
    assert f"Bearer {MASK}" in text


def test_normal_records_are_unchanged(caplog) -> None:
    install_logging_safety()
    caplog.set_level(logging.DEBUG)
    logger = logging.getLogger("arbitrary.test")
    logger.warning("普通记录 %s", "参数")
    assert caplog.records[-1].getMessage() == "普通记录 参数"


def test_install_is_idempotent() -> None:
    install_logging_safety()
    first = logging.getLogRecordFactory()
    install_logging_safety()
    assert logging.getLogRecordFactory() is first


def test_agent_mcp_integrity_error_hides_parameters(app_ctx) -> None:
    install_logging_safety()
    secret = "AIW-DB-ERROR-SECRET"
    client_json = (
        '{"name":"x","mcp_config":{"type":"http_mcp","url":"http://x/?token=' + secret + '"}}'
    )

    async def write_duplicate() -> str:
        async with app_ctx.app.state.console_sessionmaker() as db:
            await db.execute(
                insert(AgentMcp).values(
                    agent_id="agent",
                    name="x",
                    position=0,
                    client_json=client_json,
                ),
            )
            await db.commit()
            try:
                await db.execute(
                    insert(AgentMcp).values(
                        agent_id="agent",
                        name="x",
                        position=1,
                        client_json=client_json,
                    ),
                )
                await db.commit()
            except IntegrityError as exc:
                await db.rollback()
                return str(exc)
        return ""

    import asyncio

    message = asyncio.run(write_duplicate())
    assert message
    assert secret not in message


def test_exception_traceback_is_masked(caplog) -> None:
    install_logging_safety()
    caplog.set_level(logging.DEBUG)
    logger = logging.getLogger("arbitrary.test")
    try:
        raise RuntimeError(f"cannot reach http://svc:{SECRET}@example.test/mcp?token={SECRET}")
    except RuntimeError:
        logger.exception("连接失败")
    text = caplog.handler.format(caplog.records[-1])
    assert "RuntimeError" in text
    assert "example.test/mcp" in text
    assert SECRET not in text

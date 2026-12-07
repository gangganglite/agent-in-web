import copy
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

from app.shared.constants import MASK


def _query_items(url: str) -> list[tuple[str, str]]:
    return parse_qsl(urlsplit(url).query, keep_blank_values=True)


def _split_userinfo(netloc: str) -> tuple[str, str]:
    userinfo, separator, host = netloc.rpartition("@")
    return (userinfo, host) if separator else ("", netloc)


def _userinfo_values(url: str) -> list[str]:
    userinfo, _ = _split_userinfo(urlsplit(url).netloc)
    if not userinfo:
        return []
    username, _, password = userinfo.partition(":")
    return [value for value in (userinfo, username, password) if value]


def mask_query_values(url: str) -> str:
    parts = urlsplit(url)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    query = "&".join(f"{quote_plus(key)}={MASK}" for key, _ in pairs)
    userinfo, host = _split_userinfo(parts.netloc)
    netloc = f"{MASK}@{host}" if userinfo else host
    return urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))


def restore_masked_query(new_url: str, old_url: str) -> str:
    old_values = dict(_query_items(old_url))
    parts = urlsplit(new_url)
    items = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        items.append((key, old_values.get(key, "") if value in ("", MASK) else value))
    userinfo, host = _split_userinfo(parts.netloc)
    netloc = parts.netloc
    if userinfo == MASK:
        old_userinfo, _ = _split_userinfo(urlsplit(old_url).netloc)
        netloc = f"{old_userinfo}@{host}" if old_userinfo else host
    return urlunsplit((parts.scheme, netloc, parts.path, urlencode(items), parts.fragment))


def mask_client(client: dict) -> dict:
    out = copy.deepcopy(client)
    config = out["mcp_config"]
    if config["type"] == "http_mcp":
        config["headers"] = {key: MASK for key in (config.get("headers") or {})}
        config["url"] = mask_query_values(config["url"])
    else:
        config["env"] = {key: MASK for key in (config.get("env") or {})}
    return out


def secret_values(client: dict) -> list[str]:
    config = client.get("mcp_config")
    if not isinstance(config, dict):
        return []
    values = []
    if config.get("type") == "http_mcp":
        headers = config.get("headers")
        if isinstance(headers, dict):
            values.extend(headers.values())
        url = config.get("url")
        if isinstance(url, str):
            values.extend(value for _, value in _query_items(url))
            values.extend(_userinfo_values(url))
    else:
        env = config.get("env")
        if isinstance(env, dict):
            values.extend(env.values())
    return [str(value) for value in values if value]


def merge_update(stored: dict, incoming: dict) -> dict:
    merged = copy.deepcopy(incoming)
    old = stored["mcp_config"]
    new = merged["mcp_config"]
    if old["type"] != new["type"]:
        return merged
    for field in ("headers", "env"):
        if field in new and new[field]:
            new[field] = {
                key: (old.get(field) or {}).get(key, "") if value in ("", MASK) else value
                for key, value in new[field].items()
            }
    if new["type"] == "http_mcp":
        new["url"] = restore_masked_query(new["url"], old["url"])
    return merged


def scrub(message: str, client: dict) -> str:
    for value in secret_values(client):
        message = message.replace(value, MASK)
        message = message.replace(quote_plus(value), MASK)
    return message

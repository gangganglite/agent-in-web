import os

from mcp.server.mcpserver import MCPServer

server = MCPServer("stdio-test")


@server.tool()
def stdio_echo() -> str:
    return "stdio-ok"


@server.tool()
def stdio_env_marker() -> str:
    return os.environ.get("AIW_TEST_MCP_ENV", "missing")


if __name__ == "__main__":
    server.run("stdio")

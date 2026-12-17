import sys

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("orders-server", version="1.0.0")


@mcp.tool(annotations={"read_only": True})
def get_order(order_id: str) -> str:
    """Fetch order details by order_id."""
    return f"Order {order_id}: shipped"


@mcp.tool(annotations={"read_only": True})
def list_orders(customer_id: str, limit: int = 20) -> list[str]:
    """Search orders with filtering and pagination."""
    return ["1042", "1043"]


@mcp.tool(annotations={"destructive": True})
def cancel_order(order_id: str) -> str:
    """Cancel a pending order."""
    return f"Order {order_id}: cancelled"


if __name__ == "__main__":
    if sys.argv[1:] == ["--http"]:
        import uvicorn

        uvicorn.run(mcp.streamable_http_app(), host="127.0.0.1", port=8090)
    else:
        mcp.run()

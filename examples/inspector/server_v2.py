from mcp.server.mcpserver import MCPServer

mcp = MCPServer("orders-server", version="1.1.0")


@mcp.tool(annotations={"read_only": True})
def get_order(order_id: str) -> str:
    """Fetch order details and line items by order UUID."""
    return f"Order {order_id}: shipped"


@mcp.tool(annotations={"read_only": True})
def list_orders(customer_id: str, status: str = "all", limit: int = 20) -> list[str]:
    """Search orders with filtering and pagination."""
    return ["1042", "1043"]


@mcp.tool(annotations={"destructive": True, "idempotent": True})
def cancel_order(order_id: str) -> str:
    """Cancel a pending order."""
    return f"Order {order_id}: cancelled"


@mcp.tool(annotations={"read_only": True})
def export_orders(format: str = "json") -> str:
    """Export order history as CSV or JSON."""
    return "[]"


if __name__ == "__main__":
    mcp.run()

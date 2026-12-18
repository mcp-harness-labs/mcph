# Server: orders

- Transport: stdio
- Identity: orders-server 1.0.0
- Protocol: MCP 2026-07-28
- Tools:    3 tools, 208 estimated tokens

## get_order (62 tokens)

### Parameters (38 tokens)

  - order_id (string, required)

### Tool Description (10 tokens)

```
Fetch order details by order_id.
```

## list_orders (85 tokens)

### Parameters (58 tokens)

  - customer_id (string, required)
  - limit (integer, optional, default: 20)

### Tool Description (13 tokens)

```
Search orders with filtering and pagination.
```

## cancel_order (61 tokens)

### Parameters (39 tokens)

  - order_id (string, required)

### Tool Description (7 tokens)

```
Cancel a pending order.
```

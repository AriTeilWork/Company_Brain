# API

Place HTTP routes and API boundary logic here. Versioned routes live under
`v1/`. The `GET /api/v1/health` endpoint verifies that the application is
running.

`GET /api/v1/customers` provides a paginated, case-insensitive search
by customer ID or organisation name.

`GET /api/v1/customers/{customer_id}` returns one customer record
or HTTP 404 when it does not exist.

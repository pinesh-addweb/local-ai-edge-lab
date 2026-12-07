# Lumora Cloud API v2: Reference

Fictional example data for testing.

## Authentication

Every request needs the header `X-Lumora-Key: <api key>`. Keys are created in the developer portal
and can be restricted to read-only. Base URL: `https://api.lumora.example/v2`.

## Rate limits

120 requests per minute per key. Exceeding it returns HTTP `429 Too Many Requests` with a
`Retry-After` header in seconds. Bulk endpoints count as 5 requests.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/v2/devices` | List devices (paginated with `cursor`, max `limit=100`) |
| GET | `/v2/devices/{id}` | Device details and battery level |
| POST | `/v2/devices/{id}/commands` | Send a command: `start`, `pause`, `dock`, `spot` |
| GET | `/v2/devices/{id}/maps` | Saved floor maps |
| DELETE | `/v2/devices/{id}/maps/{map_id}` | Delete a saved map |
| POST | `/v2/webhooks` | Register a webhook URL |

Example command body: `{"command": "dock"}`. Commands are queued and acknowledged with HTTP `202 Accepted`.

## Webhooks

Events: `device.error`, `device.docked`, `cleaning.finished`, `firmware.updated`.
Each webhook request is signed with HMAC-SHA256; the signature is in the `X-Lumora-Signature` header.
Verify it with your webhook secret and reject requests older than 5 minutes (`X-Lumora-Timestamp`).
Failed deliveries are retried 3 times: after 1, 5 and 30 minutes.

## Errors

`401` invalid or missing key · `403` key is read-only · `404` unknown device · `409` device offline ·
`429` rate limit exceeded.

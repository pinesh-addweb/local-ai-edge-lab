# Lumora App and Firmware: Release Notes

Fictional example data for testing.

## Firmware 3.3.0 (2026-11-20)

- Removed the legacy API v1; all integrations must use API v2.
- New "No-go lines" in the app to block areas.
- Eco mode runtime improved from 130 to 140 minutes.

## Firmware 3.2.1 (2026-10-02)

- Fixed false E05 "dust bin missing" alarms after emptying the bin.
- Fixed Wi-Fi reconnect after router restarts.

## Firmware 3.2.0 (2026-09-10)

- Added Carpet Boost (automatic Turbo on carpets).
- Added the `firmware.updated` webhook event.
- Known issue: E05 may appear by mistake (fixed in 3.2.1).

## Firmware 3.1.0 (2026-06-15)

- Added Spot mode.
- Maximum saved maps increased from 2 to 4.

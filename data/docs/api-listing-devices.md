# Listing devices with the API

Applies to: fleet manager API version 2

## What it means

GET /api/v2/devices returns the servers the fleet manager knows about, one page at a time, with basic fields only unless you ask for more.

## How paging works

- Each page holds 50 devices by default.
- Set pageSize to get up to 200 devices per page, for example ?pageSize=200.
- The response includes total and nextPage. Keep calling with the page value until nextPage is empty.

## Getting more detail

- By default each device has its ID, name, model, health and firmware version.
- Add include=hardware to get memory size, CPU count and disks, for example ?include=hardware&pageSize=200.
- Responses with hardware details are larger and slower, so request them only when you need them.

## Common mistakes

- Reading only the first page and assuming that's the whole fleet.
- Setting pageSize above 200, which returns 400 Bad Request.
- Forgetting include=hardware and then looking for memory fields that aren't there.

## When to escalate

If total doesn't match the number of servers you see in the fleet manager, collect the request URL and the total value, and contact fleet manager support.

## Related

API sessions and 401 errors.

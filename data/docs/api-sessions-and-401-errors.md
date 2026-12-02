# API sessions and 401 errors

Applies to: fleet manager API version 2

## What it means

Every API call needs a session token. A token expires 60 minutes after you sign in, and after that every call returns 401 Unauthorized.

## Common causes

- A script signs in once and keeps using the same token for more than an hour.
- The account's password changed, which ends all of its sessions.
- An administrator signed the account out or disabled it.
- The token is sent in the wrong header.

## How to fix

1. Sign in with POST /api/v2/sessions, sending the user name and password. The response contains the token.
2. Send the token in the X-Auth-Token header on every call.
3. When a call returns 401, sign in again once, then retry the call. Don't retry in a tight loop.
4. For long scripts, sign in again every 50 minutes, before the token expires.
5. Use a dedicated service account for scripts, so password changes for people don't break them.

## When to escalate

If you get 401 right after signing in with a new token, collect the time, the endpoint and the response body (without the token), and contact fleet manager support.

## Related

Listing devices with the API.

# DSC-102: Sign-in to the management controller failed

Applies to: fleet manager 3.0 and later

## What it means

Discovery reached the server's management controller, but the controller rejected the user name or password saved in the discovery job.

## Common causes

- Controller passwords were rotated, and the discovery job still holds the old ones.
- The account was locked after too many failed sign-in attempts.
- The account was deleted, or no longer has administrator rights on the controller.
- Some servers use different credentials from the rest of the range.

## How to fix

1. Sign in to one affected controller by hand with the saved credentials to confirm they fail.
2. Update the credentials in the discovery job. If servers use different passwords, split them into separate jobs.
3. If the account is locked, unlock it on the controller or wait for the lockout period to end. Rerunning discovery right away can lock it again.
4. Rerun discovery for the affected servers only.

## When to escalate

If manual sign-in works but discovery still reports DSC-102, collect the job ID, one device ID and the time of the failure, and contact fleet manager support.

## Related

DSC-101: can't reach the management controller. Jobs stay in Queued.

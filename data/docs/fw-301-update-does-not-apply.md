# FW-301: The firmware update doesn't apply to this server

Applies to: fleet manager 3.0 and later

## What it means

The update package doesn't match the server's model or its current firmware version, so the fleet manager skipped the update on that server.

## Common causes

- The package was built for a different server model.
- The server's current firmware is too old, and an earlier update must be installed first.
- The server already has the same or a newer version.
- The package file is damaged or only partly downloaded.

## How to fix

1. Open the job's details and note the model and current firmware version of each failed server.
2. Compare them with the package's supported models and minimum version, listed in its release notes.
3. If the firmware is too old, install the required earlier version first, then this one.
4. Download the package again and check its checksum if you suspect damage.
5. Rerun the update on the failed servers only.

## When to escalate

If the model and versions match the release notes but FW-301 continues, collect the job ID, the package name and one device ID, and contact fleet manager support.

## Related

Jobs stay in Queued. JOB-201: a job ran past its time limit.

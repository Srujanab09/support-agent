# Alerts stop arriving

Applies to: fleet manager 3.0 and later

## What it means

Servers send alerts, such as fan or power supply failures, from their management controllers to the fleet manager. If none arrive, problems can go unnoticed.

## Common causes

- Alert forwarding on the controllers points to an old fleet manager address.
- A firewall blocks the alert port between the management network and the fleet manager.
- The fleet manager's alert service stopped.
- An alert filter or maintenance window is hiding new alerts.

## How to fix

1. Check whether alerts stopped for all servers or only some. Only some points to those servers' settings or network.
2. On one affected controller, confirm alerts are forwarded to the current fleet manager address.
3. Send a test alert from that controller and see whether it arrives.
4. Ask your network team to confirm the alert port is open from the management network.
5. Check the fleet manager for active alert filters or maintenance windows, and that the alert service is running.

## When to escalate

If a test alert doesn't arrive and the network path is open, collect the controller address, the test time and the fleet manager version, and contact fleet manager support.

## Related

DSC-101: can't reach the management controller.

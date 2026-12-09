---
slug: slack-integration
title: Reconnecting CloudDesk notifications to Slack
category: integration
tags: [slack, integration, notifications, reconnect]
summary: Check workspace authorization and notification settings for a Slack integration.
---
# Reconnecting CloudDesk notifications to Slack

## Confirm integration status

Ask a workspace administrator to verify that the Slack integration is still connected and that the selected channel is available to the integration. Check whether notifications are failing for one channel or for the whole workspace.

## Reauthorize carefully

If authorization has expired, reconnect from CloudDesk's integration settings and approve only the requested workspace permissions. Do not ask the customer to send an OAuth token or an authorization URL containing a code.

## Escalate ongoing failures

Record a request ID, a recent notification time, and the affected channel name. Route persistent delivery failures to Integrations Support without copying private channel messages into the ticket.

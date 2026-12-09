---
slug: api-authentication
title: Checking API authentication safely
category: api_failure
tags: [api, authentication, token, security]
summary: Verify API credential configuration without exposing credentials to support.
---
# Checking API authentication safely

## Verify the integration configuration

Confirm that the integration is using the expected CloudDesk environment and that its credential has not expired or been revoked. Check the authorization header format and the scope assigned to the integration.

## Keep credentials private

Never ask a customer to paste an API key, bearer token, or secret into a ticket. If a credential may have been exposed, recommend revoking and rotating it through the account's security settings.

## Escalate persistent authorization errors

Provide the HTTP status, endpoint, request ID, and approximate timestamp to API Support. Redact authorization headers and customer data from logs before sharing them.

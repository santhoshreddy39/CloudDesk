---
slug: sso-login-troubleshooting
title: Troubleshooting SSO login errors
category: login_issue
tags: [sso, saml, login, identity-provider]
summary: Checks for a CloudDesk workspace when single sign-on redirects fail.
---
# Troubleshooting SSO login errors

## Confirm the scope

Ask whether one person or the whole workspace is affected and record the time of the latest failed attempt. Check the CloudDesk service status before changing identity settings. Do not ask the customer to send passwords, recovery codes, or private signing keys.

## Check the connection

The workspace administrator can verify that the identity-provider application is enabled and that its callback URL matches the value shown in CloudDesk workspace settings. Confirm that the user's account is active in both systems. Test with one user before applying a change to the full team.

## Escalate persistent failures

If several users remain blocked after these checks, capture the timestamp and a redacted error message, then route the case to Identity Support. Never request an unredacted SAML assertion or signing secret.

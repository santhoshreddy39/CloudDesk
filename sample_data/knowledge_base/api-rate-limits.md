---
slug: api-rate-limits
title: Understanding API rate limits and HTTP 429 responses
category: api_failure
tags: [api, rate-limit, http-429, retry]
summary: Help integrators diagnose rate limits and retry requests safely.
---
# Understanding API rate limits and HTTP 429 responses

## Interpret a 429 response

An HTTP 429 response means the client sent requests faster than the applicable limit. Confirm which API endpoint, time window, and integration are affected before changing the customer's workload.

## Retry responsibly

Use exponential backoff with jitter and honor a server-provided retry delay when present. Avoid immediate repeated retries, which can extend the interruption. Compare request volume with the customer's plan limits.

## Escalate continuing failures

If the documented limit appears to be exceeded unexpectedly, capture timestamps, endpoint names, and request IDs. Do not include access tokens or full request payloads in the support case.

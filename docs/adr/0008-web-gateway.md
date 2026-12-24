# ADR 8: Keep tokens out of the browser

**Status:** accepted

## Decision

The Next.js server holds the access token in an httpOnly, SameSite=Strict cookie and forwards calls to the API. Browser code never sees a token, and only the web app is public.

## Consequences

- A script injected into the page cannot steal the token.
- Every call has one extra hop.
- Mobile apps would call the API directly with their own OIDC flow, or through a gateway.

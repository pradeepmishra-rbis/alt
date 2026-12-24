# ADR 5: Verify standard tokens and simulate the provider

**Status:** accepted

## Context

The platform needs OIDC, roles and a second factor. The demonstration must start with one command and let one presenter act as nine people.

## Decision

The API verifies RS256 tokens against published keys, with issuer, audience and expiry. A small simulator issues them: signing in is choosing a person, and the one-time codes are real time-based codes shown on the screen. Production mode refuses the simulator.

Keycloak was considered for the local provider. It adds about 750 MB and a login form at each of the role changes in a 15-minute demonstration, and it would prove nothing more about the API.

## Consequences

- Moving to Okta, Entra ID or Cognito changes settings and the web app's sign-in page, which must gain the authorization code flow with PKCE. The API changes only if the provider names its role claim differently.
- The browser sign-in flow itself is not demonstrated.

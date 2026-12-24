# Security

## Layers

```mermaid
flowchart TB
    b([Browser]) -->|httpOnly, SameSite=Strict cookie| web
    subgraph web [Web app]
        csrf[Same-site check on writes] --> csp[Content security policy with nonces]
    end
    web -->|bearer token| api
    subgraph api [API]
        rate[Rate limit] --> jwt[Verify signature, issuer, audience, expiry] --> role[Role] --> own[Ownership] --> step[One-time code, five minutes] --> sod[Separate people]
    end
    api --> db
    subgraph db [PostgreSQL]
        rls[Row-level security] --- grants[Two roles with narrow grants] --- trg[Triggers and constraints]
    end
    idp[Identity provider] -.public keys.-> api
```

A failure in one layer is caught by another. For example, if a query forgot to filter by investor, row-level security would still return nothing.

## Roles

| Role | Prepares | Decides or releases | Sees |
|---|---|---|---|
| Investor | Own subscriptions | | Own records only |
| Operations analyst | Subscriptions, documents, break and adjustment proposals | | All, personal data masked |
| Operations manager | Break proposals, adjustments | First approval, retries, replays | All, personal data masked |
| Compliance officer | Identity checks | Second approval | Investors, eligibility, audit |
| Settlement officer | | Releases instructions | Settlement |
| Finance controller | | Third approval, breaks, adjustments | Ledger, reconciliation |
| Auditor | | | Everything, read-only |
| System administrator | | | Operations, not investor finances |

Attributes narrow these further: the investor in the token, the amount of the transaction, who prepared it, and delegations with start and end dates.

## Separation of duties

- Nobody approves a transaction they prepared.
- Each required approval comes from a different person.
- The person who releases an instruction is not one of the preparers.
- Breaks, adjustments and partial settlements need a proposer and a different approver.
- A delegate acts under their own name, and the record shows on whose behalf.

## Identity

The API accepts RS256 tokens from the configured OIDC issuer and knows nothing about passwords. The bundled provider is a simulator: signing in means choosing a person, and the authenticator app is drawn on the screen. Its codes are real RFC 6238 codes and are really checked. With `AITP_ENVIRONMENT=production` the platform refuses to start in demonstration mode, with default secrets or with an identity provider that does not use HTTPS.

## Data protection

- Tax IDs and email addresses are masked in every response.
- Uploaded documents are stored by version with a SHA-256 hash, size limits and allowed types, and are sent as downloads.
- The audit trail is a hash chain per subject. Changing a record breaks every later hash.
- TLS and encryption at rest come from the platform: see [deployment](deployment.md). Locally, traffic between containers is not encrypted.
- Secrets come from environment variables, and from AWS Secrets Manager in the cloud definitions. None is in the repository except local defaults, which are named as such.

## OWASP Top 10

| Risk | Answer here |
|---|---|
| Broken access control | Role, ownership and row-level security. Tests try the wrong role and the wrong investor |
| Security misconfiguration | Non-root, read-only containers with no capabilities. Strict production start-up |
| Software supply chain | Locked versions, `pip-audit` and `npm audit` in CI, actions pinned by commit |
| Cryptographic failures | Standard libraries only. No home-made cryptography |
| Injection | Bound parameters, typed input, React escaping, nonce-based content policy |
| Insecure design | Database rules, separation of duties, [threat model](threat-model.md) |
| Authentication failures | Delegated to OIDC. Short tokens, one-time code for high-risk actions |
| Integrity failures | Idempotency keys, manifests with checksums, append-only journals |
| Logging and alerting failures | Structured logs, audit trail, alert rules |
| Mishandled exceptional conditions | Exception state, dead letters, no silent drops |

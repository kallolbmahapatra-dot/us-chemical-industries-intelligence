# D-32 — SEC User-Agent contact value

**Date supplied:** 2026-11-23  
**Decision:** Owner supplied the monitored SEC contact email.  
**Status:** Value recorded; runtime configuration and live SEC preflight remain pending.

## Approved configuration

```dotenv
CII_SEC_UA_ORG=Chemical Industries Intelligence (CII)
CII_SEC_UA_EMAIL=<owner contact address; redacted from the repository 2026-12-03, held only in the deployment environment as CII_SEC_USER_AGENT_EMAIL>
```

The application must construct a descriptive SEC HTTP User-Agent from these values. The contact email is an operational contact identifier, not an authentication credential or secret.

## Handling and verification

- Use this email only as the contact value in SEC request identification and related runtime configuration.
- Do not place credentials, API keys, passwords or tokens in this record.
- The value is intended to be transmitted in outbound SEC request headers and is therefore not private when requests are made.
- M1 must still verify that the configured User-Agent is actually sent, that SEC access succeeds, and that the measured request rate stays within the project limit.
- This record does not claim that any live SEC request or M1 preflight has been executed.

## Baseline integrity

This is a supplemental decision record outside the sealed `architecture-design/v0.9.3/` package. It does not modify that package or `main`.

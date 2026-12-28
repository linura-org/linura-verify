# Security policy

Linura Verify is in design review. There is no supported production release. Reports about the current code and proposed trust boundaries are welcome.

## Private reporting

Use [GitHub private vulnerability reporting](https://github.com/linura-org/linura-verify/security/advisories/new) if available. Otherwise email **security@linura.org** with Linura Verify in the subject. Keep sensitive material out of public issues, pull requests and CI logs.

Include the revision, environment, expected decision, observed decision and the smallest sanitized reproducer you can share. For a suspected soundness failure, identify the statement, affected assumptions and why the evidence should have failed. Remove credentials, proprietary code and customer data.

## Scope and response

Reports of particular interest include false acceptance, cross-target evidence reuse, changes to the approved specification during replay, untrusted code execution, data disclosure and incorrect claims of qualification.

Maintainers should isolate the affected input, suspend reliance on the affected results, identify dependent claims and preserve the evidence privately. Reproduce the failure in isolation. Arrange independent review and a regression case before reinstating affected results. Follow the [incident procedure](docs/qualification.md#5-incident-and-upgrade-procedure) for released profiles.

Repository scripts and editor tasks execute code from the checkout. Review them before running work from an unfamiliar source. Pull request checks use disposable hosted runners with read-only repository permissions. Do not supply release credentials, private evidence, privileged runners or production access to these jobs.

# Code signing with SignPath Foundation

Desktop Switch uses free code signing for open-source projects from
[SignPath Foundation](https://signpath.org) (certificate issued to SignPath
Foundation, service by [SignPath.io](https://about.signpath.io)).

The repository is ready for SignPath:

- `README.md` has the required **Privacy** and **Code signing policy** sections.
- `.github/workflows/build.yml` builds the portable release on a GitHub-hosted
  Windows runner, uploads the unsigned `Desktop Switch.exe` as a workflow
  artifact, and submits it to SignPath for Authenticode signing.
- `signpath/artifact-configuration.xml` is the SignPath artifact configuration
  (one `Desktop Switch.exe` inside the workflow artifact ZIP).
- The same workflow rebuilds the portable ZIP with the signed executable and
  uploads it as the `portable-zip` artifact.

Until SignPath approval is complete and the repository variables below are set,
the workflow skips the signing step and produces the usual unsigned ZIP.

## Values used by the workflow

These are the default SignPath slugs in `.github/workflows/build.yml`. Use the
same values in the SignPath dashboard, or override them with repository
variables:

| Setting | Default value |
| --- | --- |
| Project slug | `Desktop-Switch-Open` |
| Signing policy slug | `release-signing` |
| Artifact configuration slug | `portable-exe` |
| Artifact configuration file | `signpath/artifact-configuration.xml` |

## Owner steps after SignPath Foundation approves the project

1. Enable two-factor authentication on the GitHub and SignPath accounts.
2. Sign in at <https://app.signpath.io> and open the organization.
3. Under trusted build systems, add or confirm **GitHub.com**, and connect the
   project to <https://github.com/hermesagent496-cyber/Desktop-Switch-Open>.
4. Install the [SignPath GitHub App](https://github.com/apps/signpath) on the
   `Desktop-Switch-Open` repository so SignPath can read the workflow run and
   audit log.
5. Create the project with slug `Desktop-Switch-Open` and repository URL
   `https://github.com/hermesagent496-cyber/Desktop-Switch-Open`.
6. Create the artifact configuration with slug `portable-exe`. Upload
   `signpath/artifact-configuration.xml` from this repository (or paste its
   contents). It signs the `Desktop Switch.exe` PE file inside the uploaded
   workflow artifact ZIP.
7. Create the signing policy with slug `release-signing`:
   - Purpose: release signing.
   - Certificate: the SignPath Foundation certificate assigned to the project.
   - Trusted build system: GitHub.com (required for open-source signing).
   - Origin verification: enabled for the main branch / release tags, for
     example `main` and `v*`.
   - Approval process: enabled, with the project owner as approver. Every
     release then waits for a manual approval in SignPath.
8. Create a CI user for submitting signing requests and copy its API token.
   The token is shown only once; store it only in GitHub.
9. In GitHub: **Settings → Secrets and variables → Actions**:
   - Secret `SIGNPATH_API_TOKEN`: the CI user's API token.
   - Variable `SIGNPATH_ORGANIZATION_ID`: the organization ID shown by
     SignPath.
   - Optional variables to override defaults: `SIGNPATH_PROJECT_SLUG`,
     `SIGNPATH_SIGNING_POLICY_SLUG`, `SIGNPATH_ARTIFACT_CONFIGURATION_SLUG`.
   - Variable `SIGNPATH_ENABLED`: set to `true` to turn signing on.
10. Run the **Build portable Windows release** workflow (manually or by
    pushing a `v*` tag). Approve the request in SignPath when prompted, then
    download the `portable-zip` workflow artifact. The workflow waits up to one
    hour for approval.

## Verify a signed build

On Windows:

```powershell
Get-AuthenticodeSignature ".\Desktop Switch.exe" | Format-List Status, StatusMessage, SignerCertificate
```

`Status` should be `Valid` and the signer should be **SignPath Foundation**.
Do not publish a release as signed until this check passes on the downloaded
release ZIP. After the first signed release is verified, update the README
download note (removing the unsigned SmartScreen warning text) and attach the
signed ZIP to the GitHub release.

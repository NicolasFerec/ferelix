# Ferelix on Google Play

The [Android release workflow](../.github/workflows/release.yml) targets `app.ferelix` for phones, tablets and Android TV. The APK and AAB share the same source, release optimizations, version name and numeric version code. The APK is signed with the original app key. The bundle is signed with a separate upload key.

## First release

1. Finish account verification in [Play Console](https://play.google.com/console/). Create Ferelix, configure its store listing and add internal testers. Complete the privacy, data safety and app access declarations, including a working review account on an isolated demo server.
2. **Preserve APK compatibility.** Before accepting [Play App Signing](https://developer.android.com/studio/publish/app-signing), choose to import the existing app signing key using Google's encrypted export procedure. Compare the app signing certificate SHA-256 with `apksigner verify --print-certs` on an existing GitHub APK. A Google-generated app signing key would prevent in-place updates between GitHub and Play. Keep both private keys and their passwords out of the repository. Never send the raw signing keystore to Google.
3. Create a dedicated PKCS12 upload key with alias `upload` and one shared store/key password. Run the following in a private directory outside the checkout. Back up the key and password separately. Use the certificate when registering the **upload** key with Play.

```bash
umask 077
keytool -genkeypair -storetype PKCS12 -keystore upload.p12 -alias upload \
  -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=Ferelix Upload'
keytool -exportcert -rfc -keystore upload.p12 -alias upload -file upload.pem
base64 -w0 upload.p12 | gh secret set PLAY_UPLOAD_KEYSTORE_BASE64 -R NicolasFerec/ferelix
gh secret set PLAY_UPLOAD_PASSWORD -R NicolasFerec/ferelix
```

4. Run **Publish release** on `main`, product `android`, with the [shared release series](releases.md#publishing) and `google_play=bundle`. This creates a public GitHub release containing the signed APK and AAB with checksums. Download the AAB and verify it against the checksum. For the [initial upload](https://developers.google.com/android-publisher/edits), create the first internal release manually in Play Console. Confirm the signing and upload certificates, complete the declarations and start the internal test before using API publication. Install on phone and TV, verify sign-in, playback and upgrade from the GitHub APK.

## One-time CI access

Use a dedicated Google Cloud project and the [GitHub OIDC integration](https://github.com/google-github-actions/auth). The commands below assume a new pool and provider. Run them once in Cloud Shell with the intended project ID. The identity is restricted to this repository, owner, main branch, manual dispatch, environment and workflow. No service account JSON key is needed.

```bash
set -eu
project=YOUR_GOOGLE_CLOUD_PROJECT_ID
number=$(gcloud projects describe "$project" --format='value(projectNumber)')
account="ferelix-play@$project.iam.gserviceaccount.com"
pool="projects/$number/locations/global/workloadIdentityPools/ferelix-play"
gcloud services enable androidpublisher.googleapis.com iam.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com --project="$project"
gcloud iam service-accounts create ferelix-play --project="$project"
gcloud iam workload-identity-pools create ferelix-play --location=global --project="$project"
condition="assertion.repository_id == '1103378163' && assertion.repository_owner_id == '6369799'"
condition+=" && assertion.ref == 'refs/heads/main' && assertion.event_name == 'workflow_dispatch'"
condition+=" && assertion.environment == 'google-play'"
condition+=" && (assertion.workflow_ref == 'NicolasFerec/ferelix/.github/workflows/google-play.yml@refs/heads/main'"
condition+=" || (assertion.workflow_ref == 'NicolasFerec/ferelix/.github/workflows/release.yml@refs/heads/main'"
condition+=" && assertion.job_workflow_ref == 'NicolasFerec/ferelix/.github/workflows/google-play.yml@refs/heads/main'))"
gcloud iam workload-identity-pools providers create-oidc github \
  --project="$project" --location=global --workload-identity-pool=ferelix-play \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="$condition"
gcloud iam service-accounts add-iam-policy-binding "$account" --project="$project" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/$pool/attribute.repository_id/1103378163"
echo "PLAY_SERVICE_ACCOUNT=$account"
echo "PLAY_WORKLOAD_IDENTITY_PROVIDER=$pool/providers/github"
```

- In GitHub Settings → Environments create `google-play`, restrict deployments to the `main` branch, and set the two printed **environment variables**. Optionally require a reviewer.
- In [Play Console → Users and permissions](https://developers.google.com/android-publisher/getting_started), invite the service account for Ferelix only. Grant app read access and release to testing tracks. Keep production, financial, account management and tester administration permissions disabled. Configure tester lists separately in Play Console.

## Automatic internal updates

After a push to main that changes `clients/android` (excluding Markdown, .gitignore and test sources), **Schedule Android internal testing** dispatches **Google Play tests** on main with `dev-<full commit SHA>`. This preserves the existing Google identity restriction to workflow dispatch. Follow the second run for the publication result.

The workflow checks out the requested Android sources from main history, runs unit tests and release lint, validates and signs the bundle, and sends it directly to the internal track. It creates no GitHub release or tag. Only opted-in internal testers receive these builds. Closed testing and production are unchanged.

To retry a failed build, rerun **Google Play tests** after checking the internal track. A newer published version blocks a stale retry. For a dry run, dispatch the same dev version on main with **publish** unchecked.

## Subsequent manual builds

| Action | Result |
| --- | --- |
| Publish release → android → disabled (default) | GitHub APK only, no Play credentials needed |
| Publish release → android → bundle | GitHub APK and signed AAB, no Play API call |
| Publish release → android → internal | Same GitHub artifacts followed by an internal test release |
| Google Play tests → existing version → publish unchecked | Stage the test release, validate it with Google, discard the edit |
| Google Play tests → existing version → publish checked | Commit to internal or the default closed track (`alpha`) |

Run **Google Play tests** on `main` with the version alone (e.g. `0.1.0-alpha.12`). The track is independent of the version suffix. Start with validation on a version newer than the target track. Avoid concurrent edits in Play Console. The workflow reuses a matching uploaded bundle for promotion, rejects conflicting drafts and refuses downgrades. If Google rejects a release after GitHub publication, correct the configuration and run **Google Play tests** again for the same version. Check Play Console before retrying an interrupted commit. Google review and tester eligibility still apply. Production rollout stays in Play Console.

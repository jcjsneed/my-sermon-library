# My Sermon Library | Cloud edition 1.0

A private, single-owner sermon library using Streamlit Community Cloud and the Supabase schema already installed in your project. No fictional sermon records are included.

## 1. Put the application on GitHub

1. Unzip `my-sermon-library-cloud.zip`.
2. Open your private `my-sermon-library` repository on GitHub.
3. Choose **Add file → Upload files**.
4. Upload `app.py`, `library_core.py`, `requirements.txt` and this `SETUP.md` into the root of your repository (not into a nested folder). Keep the existing README.md.
5. Enter the commit message `Add My Sermon Library cloud application` and commit to the main branch.

No credentials or real records belong in GitHub.

## 2. Find your connection settings

Open your Supabase project's **Connect** dialog or **Settings → API Keys**. Copy the project URL (like `https://example.supabase.co`) and the publishable key (`sb_publishable_…`). A legacy `anon` key also works. Do not use the secret key, legacy service_role key, or database password. Keep your personal login separate from these settings.

## 3. Deploy for free

Visit https://share.streamlit.io/ and sign in using GitHub. In workspace settings / Linked accounts, authorize source control access for private repositories if prompted. Select **Create app → Yup, I have an app**. Use your `my-sermon-library` repository, `main` branch, and `app.py` entrypoint. Select an available app URL, such as `my-sermon-library` (availability is not guaranteed). In Advanced settings, use Python 3.12 and enter this in Secrets, replacing both example values:

```toml
SUPABASE_URL = "https://YOUR-PROJECT.supabase.co"
SUPABASE_KEY = "YOUR-PUBLISHABLE-KEY"
```

Save, then Deploy. Do not commit a secrets.toml file or paste any real credentials into chat. Keep the app private in the Streamlit share settings. You may be asked to sign into Streamlit before you see your app's own Supabase login. Streamlit's free service currently permits only one private app per account/workspace as described in its sharing documentation; verify your account's current limits.

Sign in to My Sermon Library using the email and password you previously created in Supabase Authentication, not your GitHub credentials or database password.

## 4. Test before adding real sermons

- Confirm all seven pages open and the empty dashboard has zero records.
- Create a test sermon and test church. Record a past date with status Preached.
- Open the Church Directory and select the test church. The sermon and date should appear. Open the same sermon and confirm its history.
- Create a planned engagement using that same sermon and church. Check that the prior-preaching warning shows the original date. Mark the new record Cancelled or remove it.
- Upload a harmless test PDF or DOCX, prepare its download, and check that the downloaded file opens. Save a test HTTPS document link if desired.
- Use Search → Church and verify the test history appears. Use Backup & Export to download a ZIP and confirm its JSON, CSV, manifest and test attachment are present.
- Sign out. Verify no library records are visible. Use a separate device or private session to check login and persistence. In Supabase confirm public registration remains disabled, the bucket is private, and RLS is enabled on all four tables. Before actual use, verify anonymous reads fail and an independent test user cannot read your records or files; remove the temporary user afterward.
- Remove test attachments and engagements first, then unused test sermons and churches.

## Data and maintenance

All record changes use the signed-in user's access token, not an admin key. The already-installed Supabase row-level security and storage policies are essential. The app does not share data between sessions or cache user records globally. Signing in again may be required after a browser refresh or host restart. It is designed for a modest personal collection and loads table rows into memory with pagination. Not built for large institutional libraries. HTTPS, app privacy, credentials, policies and quotas must be maintained on the hosting services.

Duplicate warnings match the selected sermon ID and church ID, not similar sermon titles or church names. Add each sermon and each church only once, and reuse those entries. The warning intentionally does not prevent repeat preaching. Past planned engagements remain planned until you update them. Calendar dates use the server's current date for dashboard summaries. Files are limited to 20 MB each. Document links retain the original provider's access controls.

Export CSVs for easy reading and download the independent backup ZIP regularly. The ZIP contains table records, document metadata, links, and at most 100 MB of uploaded attachment contents. Check its manifest for any missing files and download those separately. Linked documents are not copied. Orphaned files from interrupted uploads may need manual recovery from the Supabase Storage dashboard. Automatic restore and scheduled backups are not implemented. For a future migration, preserve the original database and storage backups; a developer can migrate the relational data, document objects and user ownership. If upgrading only the app host, it can keep using the same Supabase project. Free-tier services can pause or change quotas. Do not treat this as your only copy of important records.

## Troubleshooting

- Missing settings: use Streamlit App settings → Secrets and save the two entries above.
- Repository not listed: authorize Streamlit to access GitHub private repositories.
- Sign-in failure: check the account is confirmed, password correct, and the Supabase project active.
- Permission errors: verify the SQL installation, row-level security, API grants and storage policies; do not disable security or use an admin key to bypass errors.
- If a save or upload fails, check whether the record was already created before retrying.

The source has been syntax-checked and its core data and request functions tested with simulated responses. The deployed UI and live account integration still need testing against your own project. No live credentials are included.

Official hosting documentation: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy ; https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management ; https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/connect-your-github-account . Supabase key guidance: https://supabase.com/docs/guides/getting-started/api-keys .

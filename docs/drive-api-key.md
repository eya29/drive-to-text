# Google Drive API key

The app reads public Drive folders through the official [Drive API v3](https://developers.google.com/workspace/drive/api/guides/about-sdk) with an **API key**. No OAuth login and no billing account are needed. Creating a key takes about five minutes.

## 1. Create the key

1. **Create a project.** Open the [Google Cloud console](https://console.cloud.google.com/), use the project picker at the top and choose **New project** (any name, for example `drive-to-text`).
2. **Enable the Drive API.** Open the [Google Drive API page](https://console.cloud.google.com/apis/library/drive.googleapis.com), check that your project is selected, and click **Enable**.
3. **Create the key.** Go to **APIs & Services → Credentials → Create credentials → API key**.
4. **Restrict the key.** This limits the damage if it ever leaks.
   - **API restrictions:** choose **Restrict key** and select **Google Drive API** only.
   - **Application restrictions:** leave **None**. The key is used by the backend, not a browser, so a website restriction would block it.
5. **Put it in `.env`** at the repository root (copy `.env.example` first):
   ```dotenv
   DRIVE_API_KEY=your_key_here
   ```
   `.env` is git-ignored. Never commit a key. If one leaks, delete it in the console and create a new one.

## 2. Share a test folder

1. In Google Drive, create a folder and add a few PDFs and images.
2. Click **Share → General access → Anyone with the link → Viewer**. Files inside inherit this setting.
3. Copy the folder link, for example `https://drive.google.com/drive/folders/<FOLDER_ID>?usp=sharing`.

A folder left on **Restricted** is answered with *404 not found* by the API, and the app asks you to check the link and the folder's sharing setting. A folder in the trash is reported the same way.

## 3. Check the key

Enter the key without leaving it in your shell history, then list the folder:

```bash
read -rs DRIVE_API_KEY && export DRIVE_API_KEY   # paste the key, press Enter
FOLDER_ID=your_folder_id

curl -s --get "https://www.googleapis.com/drive/v3/files" \
  -H "X-Goog-Api-Key: ${DRIVE_API_KEY}" \
  --data-urlencode "q='${FOLDER_ID}' in parents and trashed = false" \
  --data-urlencode "fields=files(id,name,mimeType,size)"
```

A JSON list of files means the key works. You can also run the backend's live test:

```bash
cd backend
DRIVE_TEST_FOLDER_URL="https://drive.google.com/drive/folders/${FOLDER_ID}" uv run pytest -m live
```

## How the app uses the API

| Need | Endpoint |
|---|---|
| Check the link is a folder, get its name | [`files.get`](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/get) on the folder ID |
| List its files | [`files.list`](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/list) with `q='<id>' in parents and trashed = false` ([query syntax](https://developers.google.com/workspace/drive/api/guides/search-files)) |
| Re-read a file's type and size before processing | `files.get` on the file ID |
| Download a file | `files.get` with `alt=media` ([downloads guide](https://developers.google.com/workspace/drive/api/guides/manage-downloads)) |

Implementation notes:

- The key is sent in the `X-Goog-Api-Key` header, not the `?key=` query parameter, so it never appears in URLs or logs.
- Links shared before 2021 may carry a `resourcekey`. It is sent back in the `X-Goog-Drive-Resource-Keys` header, as described in the [resource keys guide](https://developers.google.com/workspace/drive/api/guides/resource-keys).
- Rate limits (429, or 403 with a rate-limit reason) and 5xx errors are retried with exponential backoff, following the [error handling guide](https://developers.google.com/workspace/drive/api/guides/handle-errors). See also the [usage limits](https://developers.google.com/workspace/drive/api/guides/quotas).
- Only files directly inside the folder are listed. Subfolders are not explored.

## References

- [Drive API v3 REST reference](https://developers.google.com/workspace/drive/api/reference/rest/v3)
- [Using API keys (Google Cloud)](https://docs.cloud.google.com/docs/authentication/api-keys)

# Daily outreach sender

A free GitHub Actions bot that sends a fixed number of personalised emails a day from a Gmail account. It works from a contact list, remembers who has already been emailed, and stops anyone who replies or bounces from getting another email.

Your contact list, email text and do not email list never appear in the repo in readable form. You upload them as `data.enc`, encrypted with a key that only you hold as a GitHub secret. Logs of public repos are public, so the script prints only counts, never addresses.

## Files

| File | What it is |
|---|---|
| `send_batch.py` | the sender |
| `.github/workflows/daily_send.yml` | runs the sender once a day |
| `examples/` | the layout your private files need |

## Set up your own copy

1. Fork or copy this repo. This repo ships with no data; `examples/` shows the file layout.
2. Write your three private files, following `examples/`:
   * `contacts.csv` with at least `email`, `salutation` and `status` (set to `pending`). Any other column can be used in the template, for example `{major}` or `{university}`.
   * `template.txt`, where the first line is `Subject: ...`.
   * `do_not_email.txt`, one address per line.
3. Pick a long random key and encrypt them:

   ```
   tar -czf - contacts.csv template.txt do_not_email.txt | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass pass:YOUR_KEY -out data.enc
   ```

   Upload `data.enc` to the repo. Never upload the three readable files.
4. In Gmail, turn on 2 Step Verification and make an app password (myaccount.google.com/apppasswords).
5. In the repo, open Settings, Secrets and variables, Actions, and add these secrets:
   * `DATA_KEY`, your key from step 3
   * `GMAIL_ADDRESS`
   * `GMAIL_APP_PASSWORD`, the 16 letter app password
   * `LINK`, any link you want in `{link}` (optional)
   * `SENDER_NAME`, the name shown as the sender (optional)
6. Open the Actions tab, then Daily outreach emails, then Run workflow. After that it runs every day by itself.

To change the daily amount, add a repository variable `DAILY_LIMIT` (default 400). To read your progress, download `data.enc` and decrypt it with `openssl enc -d` using the same options.

## Good practice

Gmail limits how much a normal account can send in a day, and a large volume of cold email can get an account flagged. Keep the daily amount modest, write to people who are relevant, and honour every request to stop.

"""Send up to DAILY_LIMIT outreach emails from contacts.csv through Gmail SMTP.

Runs once a day from GitHub Actions. State lives in contacts.csv (status, sent_at),
so each run picks up where the last one stopped. Anyone who replies, or whose
address bounces, is added to do_not_email.txt before sending starts.

Environment:
  GMAIL_ADDRESS       sender address, your Gmail address
  GMAIL_APP_PASSWORD  16 character Google app password (not the normal password)
  LINK                optional link, available in the template as {link}
  DAILY_LIMIT         default 400
  SENDER_NAME         name shown in the From line (optional)
  DRY_RUN             "1" prints the emails instead of sending
"""
import collections, csv, email, imaplib, os, random, re, smtplib, ssl, sys, time
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, 'contacts.csv')
DNE_PATH = os.path.join(HERE, 'do_not_email.txt')
TPL_PATH = os.path.join(HERE, 'template.txt')

ADDR = os.environ.get('GMAIL_ADDRESS', '').strip()
PWD = os.environ.get('GMAIL_APP_PASSWORD', '').replace(' ', '')
CV = os.environ.get('LINK', '').strip()
SENDER_NAME = os.environ.get('SENDER_NAME', '').strip()
LIMIT = int(os.environ.get('DAILY_LIMIT', '400'))
DRY = os.environ.get('DRY_RUN', '') == '1'
MIN_GAP, MAX_GAP = float(os.environ.get('MIN_GAP', '20')), float(os.environ.get('MAX_GAP', '45'))


def load_dne():
    if not os.path.exists(DNE_PATH):
        return set()
    return {l.strip().lower() for l in open(DNE_PATH, encoding='utf8') if l.strip() and not l.startswith('#')}


def add_dne(addrs):
    old = load_dne()
    new = sorted(a for a in addrs if a and a not in old)
    if new:
        with open(DNE_PATH, 'a', encoding='utf8') as f:
            for a in new:
                f.write(a + '\n')
    return new


def scan_inbox(contacts):
    """Suppress contacts who replied or whose address bounced (last 14 days)."""
    if DRY or not PWD:
        return []
    found = set()
    try:
        m = imaplib.IMAP4_SSL('imap.gmail.com')
        m.login(ADDR, PWD)
        m.select('INBOX', readonly=True)
        since = (datetime.now(timezone.utc).date().fromordinal(datetime.now(timezone.utc).date().toordinal() - 14)).strftime('%d-%b-%Y')
        _, data = m.search(None, 'SINCE', since)
        for num in data[0].split()[-2000:]:
            _, msg = m.fetch(num, '(BODY.PEEK[HEADER.FIELDS (FROM)] BODY.PEEK[TEXT]<0.4000>)')
            raw = b''.join(p[1] for p in msg if isinstance(p, tuple))
            text = raw.decode('utf8', 'ignore').lower()
            sender = parseaddr(text.split('\n', 1)[0].replace('from:', ''))[1]
            if sender in contacts:
                found.add(sender)
            if 'mailer-daemon' in text or 'delivery status notification' in text or 'undeliverable' in text:
                for a in re.findall(r'[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}', text):
                    if a in contacts:
                        found.add(a)
        m.logout()
    except Exception as e:
        print('inbox scan skipped:', e)
    return add_dne(found)


def render(tpl, row):
    vals = dict(row)
    vals['link'] = CV
    body = tpl.format_map(collections.defaultdict(str, vals))
    subj, body = body.split('\n', 1)
    subj = subj.replace('Subject:', '').strip()
    return subj, body.strip() + '\n'


def main():
    if not DRY and (not ADDR or not PWD):
        sys.exit('Set the GMAIL_ADDRESS and GMAIL_APP_PASSWORD secrets first.')
    rows = list(csv.DictReader(open(CSV_PATH, encoding='utf8')))
    fields = list(rows[0].keys())
    contacts = {r['email'] for r in rows}
    print('newly suppressed from inbox:', len(scan_inbox(contacts)))
    dne = load_dne()
    tpl = open(TPL_PATH, encoding='utf8').read()
    todo = [r for r in rows if r['status'] == 'pending' and r['email'] not in dne]
    for r in rows:
        if r['status'] == 'pending' and r['email'] in dne:
            r['status'] = 'skipped'
    print(f'pending {len(todo)}, sending up to {LIMIT} today')

    server = None
    if not DRY:
        server = smtplib.SMTP_SSL('smtp.gmail.com', 465, context=ssl.create_default_context())
        server.login(ADDR, PWD)
    sent = 0
    try:
        for r in todo[:LIMIT]:
            subj, body = render(tpl, r)
            if DRY:
                if sent < 3:
                    print('=' * 60, '\nTo:', r['email'], '\nSubject:', subj, '\n\n' + body)
                sent += 1
                continue
            msg = EmailMessage()
            msg['From'] = f'{SENDER_NAME} <{ADDR}>' if SENDER_NAME else ADDR
            msg['To'] = r['email']
            msg['Subject'] = subj
            msg.set_content(body)
            try:
                server.send_message(msg)
            except smtplib.SMTPRecipientsRefused:
                r['status'] = 'bad_address'
                continue
            except (smtplib.SMTPDataError, smtplib.SMTPSenderRefused, smtplib.SMTPServerDisconnected) as e:
                # Gmail daily limit or block: stop for today, try again tomorrow
                print('Gmail stopped sending:', e)
                break
            r['status'] = 'sent'
            r['sent_at'] = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')
            sent += 1
            if sent % 25 == 0:
                print('sent', sent)
                save(rows, fields)
            time.sleep(random.uniform(MIN_GAP, MAX_GAP))
    finally:
        if server:
            try:
                server.quit()
            except Exception:
                pass
        if not DRY:
            save(rows, fields)
    left = sum(1 for r in rows if r['status'] == 'pending')
    print(f'done: {"would send" if DRY else "sent"} {sent}; still pending {left}')


def save(rows, fields):
    tmp = CSV_PATH + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf8') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, CSV_PATH)


if __name__ == '__main__':
    main()

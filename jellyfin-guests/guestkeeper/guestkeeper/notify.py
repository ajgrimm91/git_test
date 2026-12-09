import smtplib
from email.message import EmailMessage


def email(cfg, to, subject, body):
    smtp = cfg.get("smtp") or {}
    if not smtp.get("host") or not to:
        print(f"(no email configured) {subject}")
        return
    msg = EmailMessage()
    msg["From"] = smtp["from_addr"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(smtp["host"], smtp.get("port", 587), timeout=30) as s:
        if smtp.get("starttls", True):
            s.starttls()
        if smtp.get("username"):
            s.login(smtp["username"], smtp["password"])
        s.send_message(msg)


def jellyfin_popup(c, user_id, header, text):
    """Show a message in any Jellyfin app the user currently has open."""
    try:
        for s in c.jellyfin.get("/Sessions", activeWithinSeconds=900):
            if s.get("UserId") == user_id and s.get("SupportsRemoteControl", True):
                c.jellyfin.post(f"/Sessions/{s['Id']}/Message",
                                {"Header": header, "Text": text, "TimeoutMs": 30000})
    except Exception as e:  # popups are best effort
        print(f"jellyfin popup failed: {e}")

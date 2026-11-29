import html
import os
import smtplib
import logging
import time
from pathlib import Path
import requests
from dotenv import load_dotenv
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from models import JobListing

logger = logging.getLogger(__name__)
load_dotenv(Path(__file__).parent / ".env")


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _get_secret(env_name: str, fallback: str | None = None) -> str | None:
    val = os.getenv(env_name) or fallback
    if not val or val.startswith("YOUR_"):
        return None
    return val.strip()


class Notifier:
    def __init__(self, config: dict):
        self.config = config.get("notifications", {})
        self.telegram = self.config.get("telegram", {})
        self.discord = self.config.get("discord", {})
        self.email = self.config.get("email", {})

    def channels(self) -> list[str]:
        """Channels that are switched on and have the credentials they need."""
        required = {
            "telegram": (("TELEGRAM_BOT_TOKEN", "bot_token"), ("TELEGRAM_CHAT_ID", "chat_id")),
            "discord": (("DISCORD_WEBHOOK_URL", "webhook_url"),),
            "email": (("EMAIL_SENDER", "sender_email"), ("EMAIL_APP_PASSWORD", "app_password")),
        }
        ready = []
        for name, secrets in required.items():
            settings = getattr(self, name)
            if not _env_bool(f"{name.upper()}_ENABLED", bool(settings.get("enabled"))):
                continue
            if all(_get_secret(env, settings.get(key)) for env, key in secrets):
                ready.append(name)
            else:
                logger.warning(f"{name} alerts are enabled but credentials are missing")
        return ready

    def send_alert(self, job: JobListing, channels: list[str]) -> list[str]:
        """Sends one alert to each channel. Returns the channels that failed."""
        failed = []
        for name in channels:
            try:
                getattr(self, f"_send_{name}")(job)
            except Exception as e:
                # Never log the exception text: request errors contain the token in the URL
                status = getattr(getattr(e, "response", None), "status_code", "")
                logger.error(f"Failed to send {name} alert: {type(e).__name__} {status}".rstrip())
                failed.append(name)
        return failed

    def _send_telegram(self, job: JobListing):
        bot_token = _get_secret("TELEGRAM_BOT_TOKEN", self.telegram.get("bot_token"))
        chat_id = _get_secret("TELEGRAM_CHAT_ID", self.telegram.get("chat_id"))
        # Plain text: Markdown parsing rejects the underscores found in job URLs
        text = (
            f"🚀 New Job Opening Found!\n\n"
            f"🏢 Company: {job.company}\n"
            f"📌 Role: {job.title}\n"
            f"📍 Location: {job.location}\n"
            f"⭐ Match Score: {job.score:.1f} / 100\n"
            f"🔗 Apply Here: {job.url}\n"
        )
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=10).raise_for_status()
        time.sleep(1)  # Telegram limits how fast one chat can be messaged

    def _send_discord(self, job: JobListing):
        webhook_url = _get_secret("DISCORD_WEBHOOK_URL", self.discord.get("webhook_url"))
        payload = {
            "embeds": [{
                "title": f"🚀 {job.company} - {job.title}",
                "url": job.url,
                "color": 5814783,
                "fields": [
                    {"name": "Location", "value": job.location or "N/A", "inline": True},
                    {"name": "Match Score", "value": f"{job.score:.1f}/100", "inline": True},
                    {"name": "Posted Date", "value": job.posted_date or "Recent", "inline": True}
                ]
            }]
        }
        requests.post(webhook_url, json=payload, timeout=10).raise_for_status()

    def _send_email(self, job: JobListing):
        sender = _get_secret("EMAIL_SENDER", self.email.get("sender_email"))
        password = _get_secret("EMAIL_APP_PASSWORD", self.email.get("app_password"))
        recipient = _get_secret("EMAIL_RECIPIENT", self.email.get("recipient_email")) or sender

        subject = f"🎯 [Job Match {job.score:.0f}/100] {job.company} - {job.title}"
        safe_title = html.escape(job.title or "")
        safe_company = html.escape(job.company or "")
        safe_location = html.escape(job.location or "India")
        safe_skills = html.escape(", ".join(job.matched_skills))
        safe_url = html.escape(job.url or "", quote=True)
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; background-color: #f8fafc; padding: 20px;">
          <div style="max-width: 600px; margin: auto; background: #ffffff; border-radius: 12px; padding: 24px; border: 1px solid #e2e8f0;">
            <h2 style="color: #0284c7; margin-top: 0;">🚀 New High-Relevance Job Opening</h2>
            <div style="font-size: 18px; font-weight: bold; color: #0f172a; margin-bottom: 8px;">{safe_title}</div>
            <p style="margin: 4px 0; color: #475569;"><strong>Company:</strong> {safe_company}</p>
            <p style="margin: 4px 0; color: #475569;"><strong>Location:</strong> {safe_location}</p>
            <p style="margin: 4px 0; color: #475569;"><strong>Match Score:</strong> <span style="color: #16a34a; font-weight: bold;">{job.score:.1f}/100</span></p>
            <p style="margin: 4px 0; color: #475569;"><strong>Skills:</strong> {safe_skills}</p>
            <div style="margin-top: 20px;">
              <a href="{safe_url}" style="background-color: #0284c7; color: #ffffff; padding: 10px 20px; border-radius: 8px; text-decoration: none; font-weight: bold; display: inline-block;">View & Apply Now</a>
            </div>
          </div>
        </body>
        </html>
        """

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = recipient
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
            server.starttls()
            server.login(sender, password)
            server.sendmail(sender, recipient, msg.as_string())

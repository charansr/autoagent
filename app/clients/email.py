"""Plain SMTP, so any provider works (Resend, SendGrid, Gmail). Unconfigured = log only."""

import logging
import smtplib
import ssl
from email.message import EmailMessage

logger = logging.getLogger(__name__)


class Mailer:
    def __init__(self, host: str | None, port: int, user: str, password: str, sender: str):
        self._host, self._port = host, port
        self._user, self._password, self._sender = user, password, sender

    def send(self, to: str, subject: str, body: str) -> None:
        if not self._host:
            logger.info("SMTP_HOST is not set; alert email not sent: %s", subject)
            return
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        message.set_content(body)
        with smtplib.SMTP(self._host, self._port, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())  # verifies the cert
            if self._user:
                smtp.login(self._user, self._password)
            smtp.send_message(message)

"""E-mail por SMTP (Brevo ou qualquer outro). Sem SMTP_HOST, só registra no log (dev)."""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

log = logging.getLogger(__name__)


def enviar(para: str, assunto: str, texto: str) -> None:
    if not settings.smtp_host:
        log.warning("SMTP não configurado; e-mail para %s | %s\n%s", para, assunto, texto)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_remetente, para, assunto
    msg.set_content(texto)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
        s.starttls()
        if settings.smtp_usuario:
            s.login(settings.smtp_usuario, settings.smtp_senha or "")
        s.send_message(msg)

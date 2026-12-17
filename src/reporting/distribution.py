"""Diffusion du reporting par e-mail.

Par défaut (mode test), le message complet est écrit dans un fichier .eml (pièces jointes comprises)
que l'on peut ouvrir dans Outlook ou Thunderbird : rien n'est envoyé. L'envoi réel n'a lieu qu'avec
``--send`` ET une configuration SMTP fournie par variables d'environnement :
TOB_SMTP_HOST, TOB_SMTP_PORT (587 par défaut), TOB_SMTP_USER, TOB_SMTP_PASSWORD.
"""
from __future__ import annotations

import mimetypes
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path


def recipients(cfg: dict, frequency: str, gate_ok: bool, regions_in_alert: list[str]) -> list[str]:
    if not gate_ok:
        return [cfg["data_team"]]
    rc = cfg["reports"][frequency]
    out = list(rc["recipients"])
    managers = cfg["regional_managers"]
    if rc.get("regional_recipients"):          # tous les responsables régionaux
        out += list(managers.values())
    else:                                      # seulement ceux des régions en alerte
        out += [managers[r] for r in regions_in_alert if r in managers]
    return list(dict.fromkeys(out))


def build_message(cfg: dict, to: list[str], subject: str, html: str, attachments: list[Path]) -> EmailMessage:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["sender"], ", ".join(to), subject
    msg.set_content("Ce rapport est au format HTML. Le classeur Excel joint contient le détail.")
    msg.add_alternative(html, subtype="html")
    for p in attachments:
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        main, sub = ctype.split("/", 1)
        msg.add_attachment(p.read_bytes(), maintype=main, subtype=sub, filename=p.name)
    return msg


def deliver(msg: EmailMessage, eml_path: Path, send: bool = False) -> str:
    eml_path.write_bytes(bytes(msg))
    if not send:
        return "test (.eml écrit, non envoyé)"
    host = os.environ.get("TOB_SMTP_HOST")
    if not host:
        raise RuntimeError("--send demandé mais TOB_SMTP_HOST n'est pas défini")
    with smtplib.SMTP(host, int(os.environ.get("TOB_SMTP_PORT", "587")), timeout=30) as s:
        s.starttls()
        if os.environ.get("TOB_SMTP_USER"):
            s.login(os.environ["TOB_SMTP_USER"], os.environ.get("TOB_SMTP_PASSWORD", ""))
        s.send_message(msg)
    return "envoyé"

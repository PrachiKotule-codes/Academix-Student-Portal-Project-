"""Email delivery for password-reset OTPs, configured by environment.

Preferred (easiest, no Gmail app password): Brevo transactional email.
Set BREVO_API_KEY + BREVO_SENDER_EMAIL in .env; the sender address must
be a verified sender in the Brevo account. Falls back to SMTP
(EMAIL_HOST etc.) when Brevo is not configured or the API call fails.
If neither is configured / both fail, the caller keeps the admin
fallback (OTP visible in Manage School + server terminal).
"""
import json
import urllib.error
import urllib.request

from django.conf import settings as django_settings
from django.core.mail import send_mail

BREVO_API_URL = 'https://api.brevo.com/v3/smtp/email'
SUBJECT = 'Your Academix password reset OTP'


def _otp_text(user, code):
    return (f'Hello {user.get_full_name() or user.username},\n\n'
            f'Your Academix password reset OTP is {code}. '
            'It is valid for 10 minutes. Do not share it with anyone.\n'
            'If you did not request this, ignore this email.')


def _otp_html(user, code):
    name = user.get_full_name() or user.username
    return (
        '<div style="font-family:Arial,sans-serif;color:#0A1931;'
        'max-width:480px;margin:0 auto;padding:24px">'
        '<h2 style="margin:0 0 12px">Academix</h2>'
        f'<p>Hello {name},</p>'
        '<p>Your password reset OTP is:</p>'
        f'<p style="font-size:28px;font-weight:bold;letter-spacing:6px;'
        f'margin:16px 0">{code}</p>'
        '<p>It is valid for 10 minutes. Do not share it with anyone.</p>'
        '<p style="color:#4A7FA7">If you did not request this, '
        'ignore this email.</p></div>')


def brevo_configured():
    return bool(getattr(django_settings, 'BREVO_API_KEY', '')
                and getattr(django_settings, 'BREVO_SENDER_EMAIL', ''))


def _send_via_brevo(user, code):
    """Returns 'sent-brevo' or 'brevo-failed:<reason>'."""
    payload = {
        'sender': {
            'name': getattr(django_settings, 'BREVO_SENDER_NAME', '') or 'Academix',
            'email': django_settings.BREVO_SENDER_EMAIL,
        },
        'to': [{'email': user.email,
                'name': user.get_full_name() or user.username}],
        'subject': SUBJECT,
        'textContent': _otp_text(user, code),
        'htmlContent': _otp_html(user, code),
    }
    request = urllib.request.Request(
        BREVO_API_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'api-key': django_settings.BREVO_API_KEY,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        },
        method='POST')
    timeout = getattr(django_settings, 'BREVO_TIMEOUT', 15) or 15
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            if resp.status in (200, 201, 202):
                return 'sent-brevo'
            return f'brevo-failed:HTTP{resp.status}'
    except urllib.error.HTTPError as exc:
        # e.g. 401 bad API key, 400 unverified sender. Never leak the key.
        return f'brevo-failed:HTTP{exc.code}'
    except Exception as exc:  # network/timeout must not break the flow
        return f'brevo-failed:{type(exc).__name__}'


def _send_via_smtp(user, code):
    """Returns 'sent-email', 'email-not-configured' or 'email-failed:<type>'."""
    if not getattr(django_settings, 'EMAIL_HOST', ''):
        return 'email-not-configured'
    try:
        send_mail(SUBJECT, _otp_text(user, code),
                  django_settings.DEFAULT_FROM_EMAIL, [user.email],
                  fail_silently=False)
        return 'sent-email'
    except Exception as exc:
        return f'email-failed:{type(exc).__name__}'


def send_otp_email(user, code):
    """Brevo first, SMTP second. Returns a short status string for
    PasswordResetOTP.delivery_status:
    'sent-brevo' / 'sent-email' when delivered, otherwise the failure /
    not-configured reasons (caller then keeps the admin fallback)."""
    if not user.email:
        return 'email-none'
    statuses = []
    if brevo_configured():
        brevo_status = _send_via_brevo(user, code)
        if brevo_status == 'sent-brevo':
            return brevo_status
        statuses.append(brevo_status)
    smtp_status = _send_via_smtp(user, code)
    if smtp_status == 'sent-email':
        return smtp_status
    statuses.append(smtp_status)
    return '+'.join(statuses)

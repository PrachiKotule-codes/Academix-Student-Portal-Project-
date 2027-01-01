"""SMS delivery for password-reset OTPs, configured by environment.

Supported, in order:
1. Generic webhook: SMS_WEBHOOK_URL (+ optional SMS_WEBHOOK_TOKEN bearer)
   POST JSON {"phone": ..., "message": ...}
2. Twilio: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER
3. Fast2SMS: FAST2SMS_API_KEY (route=q)
If none is configured, returns 'not-configured' and the OTP stays
available to the school admin in Manage School + server console (demo).
"""
import base64
import json
import os
import urllib.parse
import urllib.request


def _post(url, data, headers, timeout=6):
    req = urllib.request.Request(url, data=data, headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


def send_otp_sms(phone, code):
    message = (f'Your Academix password reset OTP is {code}. '
               'It is valid for 10 minutes. Do not share it with anyone.')
    digits = ''.join(ch for ch in phone if ch.isdigit())
    try:
        webhook = os.environ.get('SMS_WEBHOOK_URL', '')
        if webhook:
            headers = {'Content-Type': 'application/json'}
            token = os.environ.get('SMS_WEBHOOK_TOKEN', '')
            if token:
                headers['Authorization'] = f'Bearer {token}'
            _post(webhook, json.dumps({'phone': phone, 'message': message}).encode(), headers)
            return 'sent-webhook'
        sid = os.environ.get('TWILIO_ACCOUNT_SID', '')
        token = os.environ.get('TWILIO_AUTH_TOKEN', '')
        from_number = os.environ.get('TWILIO_FROM_NUMBER', '')
        if sid and token and from_number:
            to = phone if phone.startswith('+') else '+91' + digits[-10:]
            data = urllib.parse.urlencode(
                {'To': to, 'From': from_number, 'Body': message}).encode()
            auth = base64.b64encode(f'{sid}:{token}'.encode()).decode()
            _post(f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json',
                  data, {'Authorization': f'Basic {auth}',
                         'Content-Type': 'application/x-www-form-urlencoded'})
            return 'sent-twilio'
        api_key = os.environ.get('FAST2SMS_API_KEY', '')
        if api_key:
            data = urllib.parse.urlencode(
                {'route': 'q', 'message': message, 'language': 'english',
                 'flash': '0', 'numbers': digits[-10:]}).encode()
            _post('https://www.fast2sms.com/dev/bulkV2', data,
                  {'authorization': api_key,
                   'Content-Type': 'application/x-www-form-urlencoded'})
            return 'sent-fast2sms'
    except Exception as exc:  # delivery failure must not break the flow
        return f'failed:{type(exc).__name__}'
    return 'not-configured'

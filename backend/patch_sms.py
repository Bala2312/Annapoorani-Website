import re
with open("../backend/app/services/sms_service.py", "r") as f:
    content = f.read()

replacement = """        now = datetime.now(timezone.utc)
        challenge = db.query(OTPChallenge).filter(OTPChallenge.mobile_number == mobile).first()
        if challenge and challenge.sent_at:
            sent_at = challenge.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)
            if (now - sent_at).total_seconds() < OTP_RESEND_COOLDOWN_SECONDS:
                return {"status": "cooldown", "message": "Please wait before requesting another OTP."}
        code = SMSService.generate_otp()"""

content = content.replace("""        now = datetime.now(timezone.utc)
        challenge = db.query(OTPChallenge).filter(OTPChallenge.mobile_number == mobile).first()
        if challenge and challenge.sent_at and (now - challenge.sent_at).total_seconds() < OTP_RESEND_COOLDOWN_SECONDS:
            return {"status": "cooldown", "message": "Please wait before requesting another OTP."}
        code = SMSService.generate_otp()""", replacement)

with open("../backend/app/services/sms_service.py", "w") as f:
    f.write(content)

from app.services.email_service import send_email


def send_verification_email(email, otp):
    subject = "StudyWise - Verify Your Email"

    body = f"""Welcome to StudyWise!

Your email verification code is:

{otp}

This code expires in 5 minutes.

Never share this code with anyone.

If you did not create a StudyWise account,
please ignore this email.

Best regards,
StudyWise Team
"""

    send_email(email, subject, body)


def send_password_reset_email(email, otp):

    subject = "StudyWise - Password Recovery Code"

    body = (
        "Hello,\n\n"
        "We received a request to reset your "
        "StudyWise password.\n\n"
        f"Your password recovery code is: {otp}\n\n"
        "This code expires in 5 minutes.\n\n"
        "Do not share this code with anyone.\n\n"
        "If you did not request a password reset, "
        "you can ignore this email.\n\n"
        "Best regards,\n"
        "StudyWise Security Team"
    )

    send_email(email, subject, body)

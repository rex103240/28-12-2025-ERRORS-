import smtplib
import ssl
import threading
import time
import schedule
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from datetime import datetime, timedelta
from flask import current_app
from src.models import db, Member
from src.utils.pdf_generator import generate_invoice_pdf
from src.utils.id_card_generator import generate_member_card_pdf

# --- CONFIGURATION ---
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 465
# These should ideally come from app.config, but for the new file isolation:
GMAIL_USER = "praful13120@gmail.com"  # REPLACE THIS
GMAIL_PASS = "hbvl ykmx kmku qkqr"     # REPLACE THIS (Not your login password, generate an App Password)

class EmailService:
    @staticmethod
    def _send_async(subject, recipient, body, attachments=None):
        """Internal function to handle the actual sending in a separate thread."""
        
        # --- SAFETY FILTER ---
        # blocks sending to example.com or test.com addresses to prevent errors
        if not recipient or 'example.com' in recipient or 'test.com' in recipient:
            print(f"EMAIL SKIPPED: Ignored test address {recipient}")
            return
        # ---------------------

        def send_task():
            try:
                msg = MIMEMultipart()
                msg['From'] = f"IronLifter Gym <{GMAIL_USER}>"
                msg['To'] = recipient
                msg['Subject'] = subject
                msg.attach(MIMEText(body, 'html'))

                if attachments:
                    for filename, file_data in attachments:
                        # Reset file pointer to beginning to ensure full read
                        file_data.seek(0)
                        part = MIMEApplication(file_data.read(), Name=filename)
                        part['Content-Disposition'] = f'attachment; filename="{filename}"'
                        msg.attach(part)

                context = ssl.create_default_context()
                with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, context=context) as server:
                    server.login(GMAIL_USER, GMAIL_PASS)
                    server.sendmail(GMAIL_USER, recipient, msg.as_string())
                print(f"EMAIL SENT: To {recipient} - {subject}")
            except Exception as e:
                print(f"EMAIL ERROR: Failed to send to {recipient}. Error: {e}")

        # Run in background thread to avoid freezing the UI
        thread = threading.Thread(target=send_task)
        thread.start()

    @staticmethod
    def send_welcome(member, plan, transaction):
        """Trigger 1: New Member - Welcome + Invoice + ID Card"""
        print(f"TRIGGER: Welcome Email for {member.name}")
        
        # Generate PDFs using the new ReportLab generator
        try:
            invoice_buffer = generate_invoice_pdf(transaction, member, plan)
            card_buffer = generate_member_card_pdf(member, plan)
            
            subject = f"Welcome to IronLifter Gym, {member.name}!"
            body = f"""
            <h2>Welcome to the Family!</h2>
            <p>Hi {member.name},</p>
            <p>Thank you for joining <b>IronLifter Gym</b>. We are excited to help you crush your fitness goals!</p>
            <p><b>Membership Details:</b><br>
            Plan: {plan.name}<br>
            Expires: {member.expiry_date.strftime('%d-%m-%Y')}</p>
            <p>Please find your <b>Invoice</b> and digital <b>Member ID Card</b> attached to this email.</p>
            <p>Train Hard,<br>IronLifter Team</p>
            """
            
            attachments = [
                (f"Invoice_{transaction.invoice_number}.pdf", invoice_buffer),
                (f"ID_Card_{member.id}.pdf", card_buffer)
            ]
            
            EmailService._send_async(subject, member.email, body, attachments)
        except Exception as e:
            print(f"ERROR Generating PDFs for Welcome Email: {e}")

    @staticmethod
    def send_renewal(member, plan, transaction):
        """Trigger 2: Membership Renewal - Invoice Only"""
        print(f"TRIGGER: Renewal Email for {member.name}")
        
        try:
            invoice_buffer = generate_invoice_pdf(transaction, member, plan)
            
            subject = f"Membership Renewed - {member.name}"
            body = f"""
            <p>Hi {member.name},</p>
            <p>Your membership has been successfully renewed!</p>
            <p><b>New Expiry Date:</b> {member.expiry_date.strftime('%d-%m-%Y')}</p>
            <p>Your invoice is attached.</p>
            <p>Keep Grinding,<br>IronLifter Team</p>
            """
            
            attachments = [(f"Invoice_{transaction.invoice_number}.pdf", invoice_buffer)]
            EmailService._send_async(subject, member.email, body, attachments)
        except Exception as e:
             print(f"ERROR Generating PDF for Renewal Email: {e}")

    @staticmethod
    def send_status_change(member, new_status):
        """Trigger 3: Membership Paused/Resumed"""
        print(f"TRIGGER: Status Change for {member.name} -> {new_status}")
        
        subject = f"Membership Update: {new_status}"
        action_text = "paused" if new_status == 'Inactive' else "reactivated"
        
        body = f"""
        <p>Hi {member.name},</p>
        <p>This is to inform you that your gym membership status has been changed to <b>{new_status}</b>.</p>
        <p>Your access has been {action_text}.</p>
        <p>If you did not request this, please contact the front desk immediately.</p>
        <p>Regards,<br>IronLifter Team</p>
        """
        
        EmailService._send_async(subject, member.email, body)

    @staticmethod
    def check_and_send_due_reminders(app):
        """Trigger 4: Membership Due (Background Task)"""
        with app.app_context():
            print("AUTOMATION: Checking for expiring memberships...")
            target_date = datetime.now().date() + timedelta(days=3)
            expiring_members = Member.query.filter(
                Member.expiry_date == target_date,
                Member.status == 'Active'
            ).all()
            
            for member in expiring_members:
                print(f"ALERT: Sending reminder to {member.name}")
                subject = "Reminder: Membership Expiring Soon ⏳"
                body = f"""
                <p>Hi {member.name},</p>
                <p>This is a friendly reminder that your gym membership is expiring in <b>3 days</b> on {member.expiry_date.strftime('%d-%m-%Y')}.</p>
                <p>Please renew soon to avoid interruption in your training.</p>
                <p>See you at the gym,<br>IronLifter Team</p>
                """
                EmailService._send_async(subject, member.email, body)

def start_scheduler(app):
    """Starts the background thread for due reminders"""
    def run_schedule():
        # Check immediately on start (for testing)
        EmailService.check_and_send_due_reminders(app)
        
        # Then check every day at 10:00 AM
        schedule.every().day.at("10:00").do(EmailService.check_and_send_due_reminders, app=app)
        
        while True:
            schedule.run_pending()
            time.sleep(60)

    # Daemon thread ensures it shuts down when the main app closes
    cron_thread = threading.Thread(target=run_schedule, daemon=True)
    cron_thread.start()
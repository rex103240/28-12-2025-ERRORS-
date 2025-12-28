from flask import request, jsonify, current_app
from datetime import date, datetime, timedelta
from . import api
from src.models import db, Member, Plan, Attendance
from src.utils.helpers import send_telegram_alert

# [REMOVED] kiosk_token_required decorator

@api.route('/checkin', methods=['POST'])
# [REMOVED] @kiosk_token_required
def checkin():
    # 1. INPUT VALIDATION (ID or Phone)
    data = request.get_json()
    identifier = str(data.get('member_id', '')).strip()
    
    if not identifier:
        return jsonify({'success': False, 'message': 'Please enter Member ID or Phone'})

    # Try finding by ID
    member = None
    if identifier.isdigit():
        member = Member.query.get(int(identifier))
    
    # If not found by ID, try Phone
    if not member:
        member = Member.query.filter_by(phone=identifier).first()

    if not member:
        return jsonify({'success': False, 'message': 'Member not found'})
    
    if member.status != 'Active':
        return jsonify({'success': False, 'message': 'Access Denied: Account Inactive'})

    # 2. MEMBERSHIP LOGIC (The 4 States)
    days_left = 100
    if member.expiry_date:
        days_left = (member.expiry_date - date.today()).days

    success = True
    title = f"WELCOME, {member.name.split(' ')[0].upper()}"
    message = f"Plan: {member.plan.name if member.plan else 'Standard'}"
    due_warning = None

    # STATE 1: BLOCKED (Overdue > 3 Days)
    if days_left < -3:
        success = False
        title = "ACCESS DENIED"
        message = "Membership Expired"
        due_warning = f"Your plan expired {abs(days_left)} days ago. Please renew at the desk."

    # STATE 2: GRACE PERIOD (Overdue <= 3 Days)
    elif days_left < 0:
        title = "ACCESS GRANTED" 
        due_warning = f"⚠ NOTE: Your plan expired {abs(days_left)} day(s) ago. Please renew soon!"

    # STATE 3: UPCOMING DUE (Due in next 3 days)
    elif days_left <= 3:
        days_str = "today" if days_left == 0 else f"in {days_left} days"
        due_warning = f"👋 Just a heads up! Your membership renews {days_str}."

    # STATE 4: STANDARD WELCOME
    else:
        pass

    # 3. PREVENT DOUBLE TAPS (1 Hour Cooldown)
    if success:
        one_hour_ago = datetime.now() - timedelta(hours=1)
        recent = Attendance.query.filter(
            Attendance.member_id == member.id,
            Attendance.timestamp >= one_hour_ago
        ).first()
        
        if recent:
            return jsonify({
                'success': False, 
                'message': f"Already checked in at {recent.timestamp.strftime('%I:%M %p')}"
            })
        
        new_attendance = Attendance(member_id=member.id)
        db.session.add(new_attendance)
        db.session.commit()
        
        try:
            alert_msg = f"✅ KIOSK: {member.name}"
            if due_warning: alert_msg += f"\n⚠ {due_warning}"
            send_telegram_alert(alert_msg)
        except:
            pass

    # 4. PREPARE PHOTO URL
    photo_url = '/static/img/default_user.png'
    if member.photo_path:
        photo_url = f"/static/uploads/{member.photo_path}"

    return jsonify({
        'success': success,
        'member_name': member.name,
        'photo_url': photo_url,
        'plan': member.plan.name if member.plan else 'N/A',
        'message': message,
        'due_warning': due_warning,
        'days_left': days_left
    })